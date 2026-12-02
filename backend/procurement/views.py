from datetime import datetime, timezone
from pathlib import PurePath
from uuid import uuid4

from django.db import OperationalError, connection, models
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.authentication import TokenAuthentication
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token
from .models import Organization, Membership, Opportunity, Submission, ProcurementDocument, Clarification, Evaluation, AwardDecision, AuditEvent, BidDocument, PlatformSetting
from .serializers import RegisterSerializer, OpportunitySerializer, SubmissionSerializer, SubmissionCreateSerializer

from .repository import now_iso, repository
from .serializers import BidSerializer, ReviewSerializer


def not_found(message: str) -> Response:
    return Response({"error": message}, status=status.HTTP_404_NOT_FOUND)


class HealthView(APIView):
    permission_classes = [AllowAny]
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except OperationalError:
            return Response({"status": "degraded", "service": "procureiq-django-api", "integrations": {"redis": False, "database": False, "ai": False}}, status=503)
        return Response({"status": "ok", "service": "procureiq-django-api", "integrations": {"redis": False, "database": True, "ai": False}})


class BidListCreateView(APIView):
    permission_classes = [IsAdminUser]
    def get(self, request):
        try:
            page = int(request.query_params.get("page", "1"))
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            return Response({"error": "page and limit must be integers."}, status=400)
        if page < 1 or not 1 <= limit <= 100:
            return Response({"error": "page must be positive and limit must be from 1 to 100."}, status=400)
        query = request.query_params.get("q", "").strip().casefold()
        valid_statuses = {"Draft", "Processing", "Needs review", "Completed"}
        chosen_status = request.query_params.get("status")
        if chosen_status and chosen_status != "All status" and chosen_status not in valid_statuses:
            return Response({"error": "status must be Draft, Processing, Needs review, or Completed."}, status=400)
        rows = repository.active_bids()
        if query:
            rows = [row for row in rows if query in " ".join((row["reference"], row["title"], row["department"])).casefold()]
        if chosen_status and chosen_status != "All status":
            rows = [row for row in rows if row["status"] == chosen_status]
        start = (page - 1) * limit
        return Response({"data": rows[start:start + limit], "total": len(rows), "page": page, "limit": limit})

    def post(self, request):
        serializer = BidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            bid = repository.create_bid(serializer.validated_data, actor_label(request.user))
        except ValueError as error:
            return Response({"error": str(error)}, status=409)
        return Response({"data": bid}, status=status.HTTP_201_CREATED)


class BidDetailView(APIView):
    permission_classes = [IsAdminUser]
    def get(self, request, bid_id):
        bid = repository.get_bid(bid_id)
        return Response({"data": bid}) if bid else not_found("Bid not found.")

    def patch(self, request, bid_id):
        existing = repository.get_bid(bid_id)
        if not existing:
            return not_found("Bid not found.")
        serializer = BidSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            return Response({"error": "Provide at least one bid field to update."}, status=400)
        values = dict(serializer.validated_data)
        try:
            bid = repository.update_bid(existing["id"], values, actor_label(request.user))
        except ValueError as error:
            return Response({"error": str(error)}, status=409)
        return Response({"data": bid})

    def delete(self, request, bid_id):
        existing = repository.get_bid(bid_id)
        if not existing:
            return not_found("Bid not found.")
        archived = repository.archive_bid(existing["id"], actor_label(request.user))
        return Response({"data": archived, "archived": True})


class BidDocumentView(APIView):
    permission_classes = [IsAdminUser]
    parser_classes = [MultiPartParser, FormParser]
    allowed_extensions = {".pdf", ".doc", ".docx", ".xls", ".xlsx"}
    max_file_size = 25 * 1024 * 1024

    def get(self, request, bid_id):
        bid = repository.get_bid(bid_id)
        return Response({"data": bid["documents"]}) if bid else not_found("Bid not found.")

    def post(self, request, bid_id):
        bid = repository.get_bid(bid_id)
        if not bid:
            return not_found("Bid not found.")
        files = request.FILES.getlist("files")
        if not files:
            return Response({"error": "Choose at least one file using the 'files' field."}, status=400)
        if len(files) > 20:
            return Response({"error": "Upload no more than 20 files at once."}, status=400)
        total = 0
        entries = []
        max_file_size = int(PlatformSetting.objects.filter(key="max_upload_mb").values_list("value", flat=True).first() or 25) * 1024 * 1024
        for uploaded in files:
            safe_name = PurePath(uploaded.name.replace("\\", "/")).name[:180]
            extension = PurePath(safe_name).suffix.lower()
            if not safe_name or extension not in self.allowed_extensions:
                return Response({"error": f"{safe_name or 'File'} must be PDF, DOC, DOCX, XLS, or XLSX."}, status=400)
            if uploaded.size <= 0 or uploaded.size > max_file_size:
                return Response({"error": f"{safe_name} must be non-empty and no larger than {max_file_size // (1024 * 1024)} MB."}, status=400)
            header = uploaded.read(8); uploaded.seek(0)
            signatures = {".pdf": header.startswith(b"%PDF-"), ".doc": header.startswith(bytes.fromhex("D0CF11E0A1B11AE1")), ".xls": header.startswith(bytes.fromhex("D0CF11E0A1B11AE1")), ".docx": header.startswith(b"PK\x03\x04"), ".xlsx": header.startswith(b"PK\x03\x04")}
            if not signatures[extension]:
                return Response({"error": f"{safe_name} contents do not match its file extension."}, status=400)
            total += uploaded.size
            entries.append({"id": str(uuid4()), "name": safe_name, "size": uploaded.size, "file": uploaded, "uploadedAt": now_iso()})
        if total > 100 * 1024 * 1024:
            return Response({"error": "The combined upload size cannot exceed 100 MB."}, status=400)
        added = repository.add_documents(bid["id"], entries, actor_label(request.user))
        return Response({"data": added, "contentStored": True}, status=status.HTTP_201_CREATED)


class BidDocumentDetailView(APIView):
    permission_classes = [IsAdminUser]
    def delete(self, request, bid_id, document_id):
        bid = repository.get_bid(bid_id)
        if not bid:
            return not_found("Bid not found.")
        removed = repository.remove_document(bid["id"], document_id, actor_label(request.user))
        return Response({"data": removed, "removed": True}) if removed else not_found("Document not found.")


class BidDocumentDownloadView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, bid_id, document_id):
        from django.http import FileResponse
        document = BidDocument.objects.filter(bid_id=bid_id, id=document_id).first()
        if not document or not document.file: return not_found("Document not found.")
        repository.add_audit("Compliance document downloaded", document.bid.reference, document.name, actor_label(request.user))
        return FileResponse(document.file.open("rb"), as_attachment=True, filename=document.name)


class VerificationJobView(APIView):
    permission_classes = [IsAdminUser]
    def get(self, request, bid_id):
        bid = repository.get_bid(bid_id)
        return Response({"data": repository.list_jobs(bid["id"])}) if bid else not_found("Bid not found.")

    def post(self, request, bid_id):
        bid = repository.get_bid(bid_id)
        if not bid:
            return not_found("Bid not found.")
        job = repository.add_job(bid["id"], actor_label(request.user))
        return Response({"data": job}, status=status.HTTP_202_ACCEPTED)


class JobListView(APIView):
    permission_classes = [IsAdminUser]
    def get(self, request):
        return Response({"data": repository.list_jobs(request.query_params.get("bidId"))})


class ReviewView(APIView):
    permission_classes = [IsAdminUser]
    def get(self, request, finding_id):
        review = repository.get_review(finding_id)
        return Response({"data": review}) if review else not_found("Review not found.")

    def post(self, request, finding_id):
        serializer = ReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = {"id": finding_id, **serializer.validated_data, "reviewer": actor_label(request.user), "createdAt": datetime.now(timezone.utc).isoformat()}
        return Response({"data": repository.save_review(review, actor_label(request.user))}, status=status.HTTP_201_CREATED)


class AuditListView(APIView):
    permission_classes = [IsAdminUser]
    def get(self, request):
        try:
            page = max(1, int(request.query_params.get("page", "1")))
            limit = min(100, max(1, int(request.query_params.get("limit", "50"))))
        except ValueError:
            return Response({"error": "page and limit must be integers."}, status=400)
        query = request.query_params.get("q", "").strip().casefold()
        event = request.query_params.get("event", "").strip()
        rows = repository.list_audit()
        rows = [row for row in rows if (not event or row["event"] == event) and (not query or query in " ".join(str(row[key]) for key in ("event", "actor", "target", "details")).casefold())]
        start = (page - 1) * limit
        return Response({"data": rows[start:start + limit], "total": len(rows), "page": page, "limit": limit, "readOnly": True})


def actor_label(user):
    return user.get_full_name() or user.username


def record_event(user, event, target, details):
    AuditEvent.objects.create(event=event, actor=actor_label(user), target=str(target), details=details)


def membership_for(user, kind=None):
    memberships = Membership.objects.filter(user=user, active=True, organization__active=True).select_related("organization")
    if kind:
        memberships = memberships.filter(organization__kind=kind)
    return memberships.first()


class RegisterView(APIView):
    permission_classes = [AllowAny]

    @transaction.atomic
    def post(self, request):
        if PlatformSetting.objects.filter(key="registration_enabled", value=False).exists():
            return Response({"error": "New account registration is currently closed."}, status=403)
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        user = User.objects.create_user(username=values["email"], email=values["email"], password=values["password"], first_name=values["name"][:150])
        organization = Organization.objects.create(name=values["organization"], kind=values["organization_kind"], registration_number=values.get("registration_number", ""))
        Membership.objects.create(user=user, organization=organization, role=Membership.Role.OWNER)
        token = Token.objects.create(user=user)
        record_event(user, "Account registered", organization.name, f"Registered {organization.kind} organization.")
        return Response({"token": token.key, "user": {"id": user.pk, "email": user.email, "name": actor_label(user)}, "organization": {"id": organization.pk, "name": organization.name, "kind": organization.kind}}, status=201)


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        identifier = str(request.data.get("email", "")).strip()
        password = request.data.get("password", "")
        account = User.objects.filter(email__iexact=identifier).first() or User.objects.filter(username__iexact=identifier).first()
        user = authenticate(request, username=account.username, password=password) if account else None
        if not user or not user.is_active:
            return Response({"error": "Email or password is incorrect."}, status=400)
        token, _ = Token.objects.get_or_create(user=user)
        orgs = Membership.objects.filter(user=user, active=True, organization__active=True).select_related("organization")
        return Response({"token": token.key, "user": {"id": user.pk, "email": user.email, "name": actor_label(user), "is_admin": user.is_superuser}, "organizations": [{"id": m.organization_id, "name": m.organization.name, "kind": m.organization.kind, "role": m.role} for m in orgs]})


class LogoutView(APIView):
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response({"data": {"logged_out": True}})


class MeView(APIView):
    def get(self, request):
        orgs = Membership.objects.filter(user=request.user, active=True, organization__active=True).select_related("organization")
        return Response({"data": {"id": request.user.pk, "email": request.user.email, "name": actor_label(request.user), "is_admin": request.user.is_superuser, "organizations": [{"id": m.organization_id, "name": m.organization.name, "kind": m.organization.kind, "role": m.role} for m in orgs]}})


class OpportunityListCreateView(APIView):
    def get(self, request):
        qs = Opportunity.objects.select_related("purchaser").prefetch_related("documents")
        if request.user.is_superuser:
            pass
        else:
            purchaser_ids = Membership.objects.filter(user=request.user, active=True, organization__active=True, organization__kind="purchaser").values_list("organization_id", flat=True)
            qs = qs.filter(models.Q(state=Opportunity.State.PUBLISHED) | models.Q(purchaser_id__in=purchaser_ids))
        q = request.query_params.get("q", "").strip()
        state = request.query_params.get("state")
        if q:
            qs = qs.filter(models.Q(title__icontains=q) | models.Q(reference__icontains=q) | models.Q(description__icontains=q))
        if state:
            qs = qs.filter(state=state)
        try:
            page, limit = max(1, int(request.query_params.get("page", 1))), min(100, max(1, int(request.query_params.get("limit", 20))))
        except ValueError:
            return Response({"error": "page and limit must be integers."}, status=400)
        total = qs.count()
        data = OpportunitySerializer(qs[(page - 1) * limit:page * limit], many=True).data
        return Response({"data": data, "total": total, "page": page, "limit": limit})

    @transaction.atomic
    def post(self, request):
        membership = membership_for(request.user, "purchaser")
        if not membership or membership.role not in ("owner", "admin"):
            return Response({"error": "An active purchasing organization owner membership is required."}, status=403)
        serializer = OpportunitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        opportunity = serializer.save(purchaser=membership.organization, reference=f"PIQ-{uuid4().hex[:10].upper()}")
        record_event(request.user, "Opportunity created", opportunity.reference, opportunity.title)
        return Response({"data": OpportunitySerializer(opportunity).data}, status=201)


class OpportunityDetailView(APIView):
    def get_object(self, request, opportunity_id):
        obj = Opportunity.objects.select_related("purchaser").prefetch_related("documents").filter(pk=opportunity_id).first()
        if not obj:
            return None
        owns = Membership.objects.filter(user=request.user, organization=obj.purchaser, active=True, organization__active=True).exists()
        return obj if (obj.state == Opportunity.State.PUBLISHED or owns or request.user.is_superuser) else None

    def get(self, request, opportunity_id):
        obj = self.get_object(request, opportunity_id)
        return Response({"data": OpportunitySerializer(obj).data}) if obj else not_found("Opportunity not found.")

    @transaction.atomic
    def patch(self, request, opportunity_id):
        obj = Opportunity.objects.filter(pk=opportunity_id).first()
        if not obj:
            return not_found("Opportunity not found.")
        if not request.user.is_superuser and not Membership.objects.filter(user=request.user, organization=obj.purchaser, active=True, organization__active=True, role__in=["owner", "admin"]).exists():
            return Response({"error": "You cannot manage this opportunity."}, status=403)
        action = request.data.get("action")
        transitions = {"publish": ("Draft", "Published"), "close": ("Published", "Closed"), "cancel": (("Draft", "Published", "Closed"), "Cancelled")}
        if action:
            if action not in transitions:
                return Response({"error": "Unknown opportunity action."}, status=400)
            before, after = transitions[action]
            if obj.state not in (before if isinstance(before, tuple) else (before,)):
                return Response({"error": f"Cannot {action} an opportunity in {obj.state} state."}, status=409)
            if action == "publish" and obj.deadline <= timezone.now():
                return Response({"error": "Deadline must be in the future to publish."}, status=400)
            if action == "publish" and not obj.purchaser.verified:
                return Response({"error": "The purchasing organization must be verified before publishing. Contact a platform administrator."}, status=409)
            obj.state = after
            if action == "publish": obj.published_at = timezone.now()
            obj.save()
            record_event(request.user, f"Opportunity {after.lower()}", obj.reference, "State transition recorded.")
            return Response({"data": OpportunitySerializer(obj).data})
        if obj.state != "Draft":
            return Response({"error": "Only draft opportunities can be edited."}, status=409)
        serializer = OpportunitySerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        obj = serializer.save()
        record_event(request.user, "Opportunity updated", obj.reference, "Draft opportunity fields updated.")
        return Response({"data": OpportunitySerializer(obj).data})


class SubmissionListCreateView(APIView):
    def get(self, request):
        qs = Submission.objects.select_related("opportunity", "contractor").prefetch_related("documents")
        sealed_count = 0
        if request.user.is_superuser:
            pass
        else:
            org_ids = Membership.objects.filter(user=request.user, active=True, organization__active=True).values_list("organization_id", flat=True)
            contractor_submissions = models.Q(contractor_id__in=org_ids)
            purchaser_submissions = models.Q(opportunity__purchaser_id__in=org_ids, opportunity__deadline__lte=timezone.now()) | models.Q(opportunity__purchaser_id__in=org_ids, opportunity__state__in=["Closed", "Awarded"])
            qs = qs.filter(contractor_submissions | purchaser_submissions).exclude(state="Draft", opportunity__purchaser_id__in=org_ids)
            purchaser_ids = Membership.objects.filter(user=request.user, active=True, organization__active=True, organization__kind="purchaser").values_list("organization_id", flat=True)
            sealed = Submission.objects.filter(
                opportunity__purchaser_id__in=purchaser_ids,
                opportunity__state="Published",
                opportunity__deadline__gt=timezone.now(),
                state__in=["Submitted", "Under Review", "Clarification Requested", "Resubmitted"],
            )
            if request.query_params.get("opportunity"):
                sealed = sealed.filter(opportunity_id=request.query_params["opportunity"])
            sealed_count = sealed.count()
        opportunity = request.query_params.get("opportunity")
        if opportunity: qs = qs.filter(opportunity_id=opportunity)
        try:
            page = max(1, int(request.query_params.get("page", 1)))
            limit = min(100, max(1, int(request.query_params.get("limit", 20))))
        except ValueError:
            return Response({"error": "page and limit must be integers."}, status=400)
        total = qs.count()
        data = SubmissionSerializer(qs[(page - 1) * limit:page * limit], many=True).data
        return Response({"data": data, "total": total, "page": page, "limit": limit, "sealed_count": sealed_count})

    @transaction.atomic
    def post(self, request):
        serializer = SubmissionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        membership = membership_for(request.user, "contractor")
        if not membership:
            return Response({"error": "An active contractor organization membership is required."}, status=403)
        if not membership.organization.verified:
            return Response({"error": "The contractor organization must be verified before submitting."}, status=403)
        opportunity = Opportunity.objects.filter(pk=values["opportunity"], state="Published").first()
        if not opportunity:
            return Response({"error": "Published opportunity not found."}, status=404)
        if opportunity.deadline <= timezone.now():
            return Response({"error": "The submission deadline has passed."}, status=409)
        if not values["proposal"].strip():
            return Response({"error": "Proposal is required."}, status=400)
        submission, created = Submission.objects.get_or_create(opportunity=opportunity, contractor=membership.organization, defaults={"submitted_by": request.user, "proposal": values["proposal"], "price": values.get("price")})
        if not created and submission.state != "Draft":
            return Response({"error": "A submission already exists for this organization and opportunity."}, status=409)
        return Response({"data": SubmissionSerializer(submission).data}, status=201 if created else 200)


class SubmissionDetailView(APIView):
    def authorized(self, request, obj):
        contractor_member = Membership.objects.filter(user=request.user, organization=obj.contractor, active=True, organization__active=True).exists()
        purchaser_member = Membership.objects.filter(user=request.user, organization=obj.opportunity.purchaser, active=True, organization__active=True).exists()
        purchaser_may_open = obj.opportunity.deadline <= timezone.now() or obj.opportunity.state in ("Closed", "Awarded")
        return request.user.is_superuser or contractor_member or (purchaser_member and purchaser_may_open and obj.state != "Draft")

    def get(self, request, submission_id):
        obj = Submission.objects.select_related("contractor", "opportunity").prefetch_related("documents").filter(pk=submission_id).first()
        if not obj or not self.authorized(request, obj): return not_found("Submission not found.")
        return Response({"data": SubmissionSerializer(obj).data, "clarifications": [{"id": c.pk, "message": c.message, "author": actor_label(c.author) if c.author_id else "Deleted account", "created_at": c.created_at} for c in obj.clarifications.all()], "evaluations": [{"score": e.score, "note": e.note, "evaluator": actor_label(e.evaluator) if e.evaluator_id else "Deleted account", "created_at": e.created_at} for e in obj.evaluations.all()]})

    @transaction.atomic
    def post(self, request, submission_id):
        obj = Submission.objects.select_related("contractor", "opportunity").filter(pk=submission_id).first()
        if not obj or not self.authorized(request, obj): return not_found("Submission not found.")
        action = request.data.get("action")
        is_contractor = Membership.objects.filter(user=request.user, organization=obj.contractor, active=True, organization__active=True).exists()
        is_purchaser = Membership.objects.filter(user=request.user, organization=obj.opportunity.purchaser, active=True, organization__active=True, role__in=["owner", "admin"]).exists()
        if action in ("submit", "resubmit", "withdraw") and not is_contractor: return Response({"error": "Contractor membership required."}, status=403)
        if action in ("review", "clarify", "evaluate", "accept", "reject") and not is_purchaser: return Response({"error": "Purchasing organization membership required."}, status=403)
        if action in ("review", "clarify", "evaluate", "accept", "reject") and obj.opportunity.deadline > timezone.now() and obj.opportunity.state not in ("Closed", "Awarded"):
            return Response({"error": "Submissions remain sealed until the opportunity deadline or closure."}, status=409)
        if action == "submit":
            if obj.state != "Draft" or obj.opportunity.deadline <= timezone.now() or not obj.documents.exists(): return Response({"error": "A draft may be submitted before deadline after at least one document is uploaded."}, status=409)
            obj.state, obj.submitted_at = "Submitted", timezone.now()
        elif action == "review" and obj.state == "Submitted": obj.state = "Under Review"
        elif action == "clarify" and obj.state in ("Submitted", "Under Review", "Resubmitted"):
            message = str(request.data.get("message", "")).strip()
            if not message: return Response({"error": "Clarification message is required."}, status=400)
            Clarification.objects.create(submission=obj, author=request.user, message=message)
            obj.state = "Clarification Requested"
        elif action == "resubmit" and obj.state == "Clarification Requested":
            message = str(request.data.get("message", "")).strip()
            if not message: return Response({"error": "A clarification response is required."}, status=400)
            Clarification.objects.create(submission=obj, author=request.user, message=message)
            obj.state = "Resubmitted"
        elif action == "withdraw" and obj.state in ("Draft", "Submitted"): obj.state = "Withdrawn"
        elif action in ("accept", "reject") and obj.state in ("Under Review", "Resubmitted"):
            obj.state = "Accepted" if action == "accept" else "Rejected"
        elif action == "evaluate" and obj.state in ("Under Review", "Resubmitted"):
            note = str(request.data.get("note", "")).strip()
            if not note: return Response({"error": "Evaluation note is required."}, status=400)
            score = request.data.get("score") or None
            if score is not None:
                try: score = float(score)
                except (TypeError, ValueError): return Response({"error": "Score must be a number from 0 to 100."}, status=400)
                if not 0 <= score <= 100: return Response({"error": "Score must be a number from 0 to 100."}, status=400)
            Evaluation.objects.create(submission=obj, evaluator=request.user, note=note, score=score)
        else: return Response({"error": "This action is invalid for the current submission state."}, status=409)
        obj.save()
        record_event(request.user, f"Submission {action}", obj.pk, f"Submission state: {obj.state}.")
        return Response({"data": SubmissionSerializer(obj).data})

    @transaction.atomic
    def patch(self, request, submission_id):
        obj = Submission.objects.filter(pk=submission_id).first()
        if not obj:
            return not_found("Submission not found.")
        if not Membership.objects.filter(user=request.user, organization=obj.contractor, active=True, organization__active=True).exists():
            return not_found("Submission not found.")
        if obj.state not in ("Draft", "Clarification Requested"):
            return Response({"error": "Only a draft or clarification-requested submission can be edited."}, status=409)
        if obj.state == "Draft" and obj.opportunity.deadline <= timezone.now():
            return Response({"error": "The submission deadline has passed."}, status=409)
        serializer = SubmissionSerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        obj.proposal = serializer.validated_data.get("proposal", obj.proposal)
        obj.price = serializer.validated_data.get("price", obj.price)
        obj.save()
        record_event(request.user, "Submission draft updated", obj.pk, "Proposal fields updated.")
        return Response({"data": SubmissionSerializer(obj).data})


class UploadView(APIView):
    parser_classes = [MultiPartParser, FormParser]
    extensions = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".txt"}

    @transaction.atomic
    def post(self, request):
        upload = request.FILES.get("file")
        opportunity_id, submission_id = request.data.get("opportunity"), request.data.get("submission")
        configured_limit = PlatformSetting.objects.filter(key="max_upload_mb").values_list("value", flat=True).first() or 25
        if not upload or upload.size <= 0 or upload.size > int(configured_limit) * 1024 * 1024:
            return Response({"error": f"Choose a non-empty file no larger than {configured_limit} MB."}, status=400)
        name = PurePath(upload.name.replace("\\", "/")).name[:180]
        extension = PurePath(name).suffix.lower()
        if extension not in self.extensions:
            return Response({"error": "Allowed file types are PDF, DOC, DOCX, XLS, XLSX, and TXT."}, status=400)
        header = upload.read(8)
        upload.seek(0)
        valid_signature = {
            ".pdf": header.startswith(b"%PDF-"),
            ".doc": header.startswith(bytes.fromhex("D0CF11E0A1B11AE1")),
            ".xls": header.startswith(bytes.fromhex("D0CF11E0A1B11AE1")),
            ".docx": header.startswith(b"PK\x03\x04"),
            ".xlsx": header.startswith(b"PK\x03\x04"),
            ".txt": b"\x00" not in header,
        }[extension]
        if not valid_signature:
            return Response({"error": "The uploaded file contents do not match the file extension."}, status=400)
        org = membership_for(request.user)
        opportunity = Opportunity.objects.filter(pk=opportunity_id).first() if opportunity_id else None
        submission = Submission.objects.select_related("opportunity", "contractor").filter(pk=submission_id).first() if submission_id else None
        if opportunity and (not org or org.organization != opportunity.purchaser or opportunity.state != "Draft"): return Response({"error": "Only the opportunity owner may add documents to a draft."}, status=403)
        if submission and (not org or org.organization != submission.contractor or submission.state not in ("Draft", "Clarification Requested")): return Response({"error": "Only the submitting contractor may upload to an editable submission."}, status=403)
        if not opportunity and not submission: return Response({"error": "Specify opportunity or submission."}, status=400)
        doc = ProcurementDocument.objects.create(organization=org.organization, opportunity=opportunity, submission=submission, uploaded_by=request.user, name=name, file=upload, size=upload.size, content_type=upload.content_type or "application/octet-stream")
        record_event(request.user, "Procurement document uploaded", name, f"Document stored ({doc.size} bytes).")
        return Response({"data": {"id": doc.pk, "name": doc.name, "size": doc.size}}, status=201)


class DocumentDownloadView(APIView):
    def get(self, request, document_id):
        from django.http import FileResponse
        doc = ProcurementDocument.objects.select_related("opportunity", "submission", "organization").filter(pk=document_id).first()
        if not doc: return not_found("Document not found.")
        owns = Membership.objects.filter(user=request.user, organization=doc.organization, active=True).exists()
        public_tender_file = bool(doc.opportunity_id and doc.opportunity.state in ("Published", "Closed", "Awarded"))
        purchaser_access = bool(doc.submission_id and doc.opportunity_id is None and doc.submission.opportunity.purchaser_id in Membership.objects.filter(user=request.user, active=True, organization__active=True).values_list("organization_id", flat=True) and (doc.submission.opportunity.deadline <= timezone.now() or doc.submission.opportunity.state in ("Closed", "Awarded")) and doc.submission.state != "Draft")
        if not (owns or public_tender_file or purchaser_access or request.user.is_superuser): return not_found("Document not found.")
        if doc.submission_id and not (owns or purchaser_access or request.user.is_superuser): return not_found("Document not found.")
        record_event(request.user, "Procurement document downloaded", doc.name, f"Document {doc.pk} accessed.")
        return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.name, content_type=doc.content_type)


class AwardView(APIView):
    @transaction.atomic
    def post(self, request, opportunity_id):
        opportunity = Opportunity.objects.filter(pk=opportunity_id).first()
        if not opportunity: return not_found("Opportunity not found.")
        if not request.user.is_superuser and not Membership.objects.filter(user=request.user, organization=opportunity.purchaser, active=True, organization__active=True, role__in=["owner", "admin"]).exists(): return Response({"error": "Purchasing organization membership required."}, status=403)
        if opportunity.state != "Closed": return Response({"error": "Close the opportunity before recording an award."}, status=409)
        submission = Submission.objects.filter(pk=request.data.get("submission"), opportunity=opportunity, state="Accepted").first()
        rationale = str(request.data.get("rationale", "")).strip()
        if not submission or not rationale: return Response({"error": "Choose an accepted submission and provide award rationale."}, status=400)
        award = AwardDecision.objects.create(opportunity=opportunity, submission=submission, decided_by=request.user, rationale=rationale, published_at=timezone.now())
        for other in Submission.objects.filter(opportunity=opportunity, state__in=["Submitted", "Under Review", "Clarification Requested", "Resubmitted", "Accepted"]).exclude(pk=submission.pk):
            other.state = "Rejected"
            other.save(update_fields=["state", "updated_at"])
            record_event(request.user, "Submission outcome published", other.pk, "Not selected for award.")
        opportunity.state = "Awarded"; opportunity.save(update_fields=["state", "updated_at"])
        record_event(request.user, "Award published", opportunity.reference, f"Selected submission {submission.pk}.")
        return Response({"data": {"opportunity": opportunity.pk, "submission": submission.pk, "rationale": award.rationale, "published_at": award.published_at}}, status=201)


class AdminOrganizationsView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        organizations = Organization.objects.prefetch_related("memberships__user").all()
        rows = [{"id": organization.pk, "name": organization.name, "kind": organization.kind, "registration_number": organization.registration_number, "verified": organization.verified, "active": organization.active, "suspension_reason": organization.suspension_reason, "members": [{"email": membership.user.email or membership.user.username, "role": membership.role, "active": membership.active} for membership in organization.memberships.all()]} for organization in organizations]
        return Response({"data": rows})

    @transaction.atomic
    def patch(self, request):
        org = Organization.objects.filter(pk=request.data.get("organization")).first()
        if not org: return not_found("Organization not found.")
        if "active" in request.data or "verified" in request.data:
            reason = str(request.data.get("reason", "")).strip()
            if not reason: return Response({"error": "A reason is required for organization moderation."}, status=400)
            if any(key in request.data and not isinstance(request.data[key], bool) for key in ("active", "verified")):
                return Response({"error": "active and verified must be JSON booleans."}, status=400)
            if "active" in request.data: org.active = bool(request.data["active"]); org.suspension_reason = "" if org.active else reason
            if "verified" in request.data: org.verified = bool(request.data["verified"])
        org.save(); record_event(request.user, "Organization moderated", org.name, request.data.get("reason", "Verification state changed."))
        return Response({"data": {"id": org.pk, "active": org.active, "verified": org.verified}})


class AdminAuditView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        try:
            page = max(1, int(request.query_params.get("page", 1)))
            limit = min(100, max(1, int(request.query_params.get("limit", 50))))
        except ValueError:
            return Response({"error": "page and limit must be integers."}, status=400)
        events = AuditEvent.objects.all()
        total = events.count()
        rows = events[(page - 1) * limit:page * limit]
        return Response({"data": [{"id": str(e.id), "event": e.event, "actor": e.actor, "target": e.target, "details": e.details, "created_at": e.created_at} for e in rows], "total": total, "page": page, "limit": limit})


class AdminSettingsView(APIView):
    permission_classes = [IsAdminUser]
    defaults = {"registration_enabled": True, "max_upload_mb": 25}

    def get(self, request):
        values = dict(self.defaults)
        for setting in PlatformSetting.objects.all():
            if setting.key in values:
                values[setting.key] = setting.value
        return Response({"data": values})

    @transaction.atomic
    def patch(self, request):
        reason = str(request.data.get("reason", "")).strip()
        if not reason:
            return Response({"error": "A reason is required to change platform settings."}, status=400)
        changes = {key: request.data[key] for key in self.defaults if key in request.data}
        if not changes:
            return Response({"error": "Supported settings: registration_enabled, max_upload_mb."}, status=400)
        if "registration_enabled" in changes and not isinstance(changes["registration_enabled"], bool):
            return Response({"error": "registration_enabled must be a boolean."}, status=400)
        if "max_upload_mb" in changes:
            if isinstance(changes["max_upload_mb"], bool):
                return Response({"error": "max_upload_mb must be an integer from 1 to 25."}, status=400)
            try: changes["max_upload_mb"] = int(changes["max_upload_mb"])
            except (TypeError, ValueError): return Response({"error": "max_upload_mb must be an integer from 1 to 25."}, status=400)
            if not 1 <= changes["max_upload_mb"] <= 25: return Response({"error": "max_upload_mb must be from 1 to 25."}, status=400)
        for key, value in changes.items():
            PlatformSetting.objects.update_or_create(key=key, defaults={"value": value, "updated_by": request.user})
        record_event(request.user, "Platform settings updated", "platform", f"{changes}; reason: {reason}")
        return self.get(request)


class OrganizationProfileView(APIView):
    def get(self, request, organization_id):
        membership = Membership.objects.filter(user=request.user, organization_id=organization_id, active=True).select_related("organization").first()
        if not membership:
            return not_found("Organization not found.")
        organization = membership.organization
        return Response({"data": {"id": organization.pk, "name": organization.name, "kind": organization.kind, "registration_number": organization.registration_number, "address": organization.address, "verified": organization.verified, "role": membership.role}})

    @transaction.atomic
    def patch(self, request, organization_id):
        membership = Membership.objects.filter(user=request.user, organization_id=organization_id, active=True, role="owner").select_related("organization").first()
        if not membership:
            return Response({"error": "Organization owner membership required."}, status=403)
        organization = membership.organization
        if not organization.active:
            return Response({"error": "Suspended organizations cannot edit their profile."}, status=403)
        allowed = {"name", "registration_number", "address"}
        changes = {key: request.data.get(key) for key in allowed if key in request.data}
        if not changes:
            return Response({"error": "Provide name, registration_number, or address."}, status=400)
        for key, value in changes.items():
            if not isinstance(value, str) or len(value) > (180 if key == "name" else 2000):
                return Response({key: ["Invalid value or field too long."]}, status=400)
            setattr(organization, key, value.strip())
        organization.save()
        record_event(request.user, "Organization profile updated", organization.name, f"Updated fields: {', '.join(changes)}.")
        return Response({"data": {"id": organization.pk, "name": organization.name, "kind": organization.kind, "registration_number": organization.registration_number, "address": organization.address}})


class AdminUsersView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        try:
            page = max(1, int(request.query_params.get("page", 1)))
            limit = min(100, max(1, int(request.query_params.get("limit", 50))))
        except ValueError:
            return Response({"error": "page and limit must be integers."}, status=400)
        queryset = User.objects.prefetch_related("procurement_memberships__organization").order_by("email")
        total = queryset.count()
        users = queryset[(page - 1) * limit:page * limit]
        data = []
        for user in users:
            data.append({"id": user.pk, "email": user.email, "name": actor_label(user), "active": user.is_active, "is_admin": user.is_superuser, "memberships": [{"organization": m.organization_id, "organization_name": m.organization.name, "role": m.role, "active": m.active} for m in user.procurement_memberships.all()]})
        return Response({"data": data, "total": total, "page": page, "limit": limit})

    @transaction.atomic
    def post(self, request):
        user = User.objects.filter(email__iexact=str(request.data.get("email", "")).strip()).first()
        organization = Organization.objects.filter(pk=request.data.get("organization")).first()
        role = request.data.get("role", "member")
        if not user or not organization:
            return Response({"error": "Choose an existing account and organization."}, status=400)
        if role not in ("owner", "member"):
            return Response({"error": "Membership role must be owner or member."}, status=400)
        membership, created = Membership.objects.get_or_create(user=user, organization=organization, defaults={"role": role})
        if not created:
            return Response({"error": "This user already has a membership in that organization."}, status=409)
        record_event(request.user, "Membership created", f"{user.email} · {organization.name}", f"role={role}")
        return Response({"data": {"membership": membership.pk, "user": user.email, "organization": organization.name, "role": role}}, status=201)

    @transaction.atomic
    def patch(self, request):
        user = User.objects.filter(pk=request.data.get("user")).first()
        if not user:
            return not_found("User not found.")
        if user.pk == request.user.pk:
            return Response({"error": "Administrators cannot suspend their own account."}, status=400)
        reason = str(request.data.get("reason", "")).strip()
        if "active" in request.data:
            if not reason:
                return Response({"error": "A reason is required for account suspension or reactivation."}, status=400)
            if not isinstance(request.data["active"], bool):
                return Response({"error": "active must be a JSON boolean."}, status=400)
            user.is_active = bool(request.data["active"])
            user.save(update_fields=["is_active"])
            Membership.objects.filter(user=user).update(active=user.is_active)
            record_event(request.user, "User account moderated", user.email, f"active={user.is_active}; reason: {reason}")
        membership = None
        if "organization" in request.data:
            if not reason: return Response({"error": "A reason is required for membership changes."}, status=400)
            membership = Membership.objects.filter(user=user, organization_id=request.data["organization"]).first()
            if not membership:
                return not_found("Membership not found.")
            if "role" in request.data:
                if request.data["role"] not in ("owner", "member"):
                    return Response({"error": "Membership role must be owner or member."}, status=400)
                membership.role = request.data["role"]
            if "membership_active" in request.data:
                if not isinstance(request.data["membership_active"], bool):
                    return Response({"error": "membership_active must be a JSON boolean."}, status=400)
                membership.active = bool(request.data["membership_active"])
            membership.save()
            record_event(request.user, "Membership updated", f"{user.email} · {membership.organization.name}", f"role={membership.role}; active={membership.active}; {reason}")
        return Response({"data": {"user": user.pk, "active": user.is_active, "membership": membership.pk if membership else None}})

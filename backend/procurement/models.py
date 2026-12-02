import uuid

from django.db import models


class Bid(models.Model):
    class Status(models.TextChoices):
        DRAFT = "Draft", "Draft"
        PROCESSING = "Processing", "Processing"
        NEEDS_REVIEW = "Needs review", "Needs review"
        COMPLETED = "Completed", "Completed"

    id = models.CharField(max_length=32, primary_key=True)
    reference = models.CharField(max_length=180, unique=True)
    title = models.CharField(max_length=180)
    department = models.CharField(max_length=180)
    deadline = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    vendors = models.PositiveIntegerField(default=0)
    progress = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} · {self.title}"


class BidDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    bid = models.ForeignKey(Bid, related_name="documents", on_delete=models.CASCADE)
    name = models.CharField(max_length=180)
    size = models.PositiveBigIntegerField()
    file = models.FileField(upload_to="compliance/%Y/%m/", null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uploaded_at"]


class VerificationJob(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"

    id = models.CharField(max_length=20, primary_key=True)
    bid = models.ForeignKey(Bid, related_name="verification_jobs", on_delete=models.CASCADE)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    message = models.CharField(max_length=240)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class ReviewDecision(models.Model):
    class Decision(models.TextChoices):
        COMPLIANT = "Compliant", "Compliant"
        NON_COMPLIANT = "Non-compliant", "Non-compliant"
        CLARIFICATION = "Request clarification", "Request clarification"

    finding_id = models.CharField(max_length=100, primary_key=True)
    decision = models.CharField(max_length=32, choices=Decision.choices)
    note = models.TextField(max_length=4000)
    reviewer = models.CharField(max_length=180)
    created_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class AuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.CharField(max_length=120)
    actor = models.CharField(max_length=180)
    target = models.CharField(max_length=240)
    details = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Organization(models.Model):
    class Kind(models.TextChoices):
        PURCHASER = "purchaser", "Purchasing organization"
        CONTRACTOR = "contractor", "Contractor"

    name = models.CharField(max_length=180)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    registration_number = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    verified = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    suspension_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]


class Membership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MEMBER = "member", "Member"
        ADMIN = "admin", "Platform administrator"

    user = models.ForeignKey("auth.User", related_name="procurement_memberships", on_delete=models.CASCADE)
    organization = models.ForeignKey(Organization, related_name="memberships", on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "organization"], name="unique_org_membership")]


class Opportunity(models.Model):
    class State(models.TextChoices):
        DRAFT = "Draft", "Draft"
        PUBLISHED = "Published", "Published"
        CLOSED = "Closed", "Closed"
        AWARDED = "Awarded", "Awarded"
        CANCELLED = "Cancelled", "Cancelled"

    purchaser = models.ForeignKey(Organization, related_name="opportunities", on_delete=models.PROTECT)
    reference = models.CharField(max_length=40, unique=True)
    title = models.CharField(max_length=180)
    description = models.TextField()
    category = models.CharField(max_length=120, blank=True)
    requirements = models.JSONField(default=list, blank=True)
    eligibility = models.JSONField(default=list, blank=True)
    deadline = models.DateTimeField()
    state = models.CharField(max_length=20, choices=State.choices, default=State.DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class ProcurementDocument(models.Model):
    class Kind(models.TextChoices):
        OPPORTUNITY = "opportunity", "Opportunity document"
        SUBMISSION = "submission", "Submission document"

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT)
    opportunity = models.ForeignKey(Opportunity, related_name="documents", null=True, blank=True, on_delete=models.CASCADE)
    submission = models.ForeignKey("Submission", related_name="documents", null=True, blank=True, on_delete=models.CASCADE)
    uploaded_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=180)
    file = models.FileField(upload_to="procurement/%Y/%m/")
    size = models.PositiveBigIntegerField()
    content_type = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)


class Submission(models.Model):
    class State(models.TextChoices):
        DRAFT = "Draft", "Draft"
        SUBMITTED = "Submitted", "Submitted"
        UNDER_REVIEW = "Under Review", "Under Review"
        CLARIFICATION = "Clarification Requested", "Clarification Requested"
        RESUBMITTED = "Resubmitted", "Resubmitted"
        ACCEPTED = "Accepted", "Accepted"
        REJECTED = "Rejected", "Rejected"
        WITHDRAWN = "Withdrawn", "Withdrawn"

    opportunity = models.ForeignKey(Opportunity, related_name="submissions", on_delete=models.PROTECT)
    contractor = models.ForeignKey(Organization, related_name="submissions", on_delete=models.PROTECT)
    submitted_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    state = models.CharField(max_length=32, choices=State.choices, default=State.DRAFT)
    proposal = models.TextField(blank=True)
    price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    receipt = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at", "-created_at"]
        constraints = [models.UniqueConstraint(fields=["opportunity", "contractor"], name="unique_org_submission_per_opportunity")]


class Clarification(models.Model):
    submission = models.ForeignKey(Submission, related_name="clarifications", on_delete=models.CASCADE)
    author = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    message = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class Evaluation(models.Model):
    submission = models.ForeignKey(Submission, related_name="evaluations", on_delete=models.CASCADE)
    evaluator = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    note = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now=True)


class AwardDecision(models.Model):
    opportunity = models.OneToOneField(Opportunity, related_name="award", on_delete=models.PROTECT)
    submission = models.ForeignKey(Submission, related_name="awards", on_delete=models.PROTECT)
    decided_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    rationale = models.TextField(max_length=4000)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PlatformSetting(models.Model):
    key = models.CharField(max_length=80, primary_key=True)
    value = models.JSONField()
    updated_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

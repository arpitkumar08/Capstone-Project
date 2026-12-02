from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Membership, Organization, ProcurementDocument


class ProcurementWorkflowTests(APITestCase):
    def tearDown(self):
        for document in ProcurementDocument.objects.all():
            if document.file:
                document.file.delete(save=False)
        super().tearDown()

    def register(self, email, kind):
        response = self.client.post("/api/v1/auth/register", {
            "email": email,
            "password": "ProcureIQ-Strong-2026!",
            "name": email.split("@")[0],
            "organization": f"{email.split('@')[0]} Org",
            "organization_kind": kind,
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.client.force_authenticate(user=None)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
        return response.data

    def test_registration_accepts_simple_four_character_password(self):
        response = self.client.post("/api/v1/auth/register", {
            "email": "simple-password@example.test",
            "password": "1234",
            "name": "Simple Password",
            "organization": "Simple Password Org",
            "organization_kind": "contractor",
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)

    def test_superuser_can_sign_in_with_email_when_username_is_different(self):
        User.objects.create_superuser(username="admin", email="admin@example.test", password="1234")
        response = self.client.post("/api/v1/auth/login", {"email": "admin@example.test", "password": "1234"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["user"]["is_admin"])

    def test_login_accepts_username_identifier(self):
        User.objects.create_user(username="contractor-login", email="contractor@example.test", password="1234")
        response = self.client.post("/api/v1/auth/login", {"email": "contractor-login", "password": "1234"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)

    def make_admin(self):
        user, _ = User.objects.get_or_create(username="admin@example.test", defaults={"email": "admin@example.test", "is_staff": True, "is_superuser": True})
        user.set_password("Admin-secret-2026!")
        user.save(update_fields=["password"])
        self.client.force_authenticate(user=user)
        return user

    def verify(self, organization_id, token):
        self.make_admin()
        response = self.client.patch("/api/v1/admin/organizations", {"organization": organization_id, "verified": True, "reason": "Test organization review"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.client.force_authenticate(user=None)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")

    def test_three_role_workflow_seals_and_awards_submission(self):
        purchaser = self.register("purchaser@example.test", "purchaser")
        self.verify(purchaser["organization"]["id"], purchaser["token"])
        deadline = timezone.now() + timedelta(days=1)
        created = self.client.post("/api/v1/opportunities", {
            "title": "Network equipment supply",
            "description": "Supply and install network equipment.",
            "category": "IT",
            "requirements": ["Provide a delivery plan"],
            "eligibility": ["Registered business"],
            "deadline": deadline.isoformat(),
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        opportunity = created.data["data"]
        published = self.client.patch(f"/api/v1/opportunities/{opportunity['id']}", {"action": "publish"}, format="json")
        self.assertEqual(published.status_code, 200, published.data)

        contractor = self.register("contractor@example.test", "contractor")
        self.verify(contractor["organization"]["id"], contractor["token"])
        submission_response = self.client.post("/api/v1/submissions", {"opportunity": opportunity["id"], "proposal": "We can complete the delivery within 30 days.", "price": "125000.00"}, format="json")
        self.assertEqual(submission_response.status_code, 201, submission_response.data)
        submission = submission_response.data["data"]
        file = SimpleUploadedFile("proposal.pdf", b"%PDF-1.4\nProcureIQ test\n", content_type="application/pdf")
        uploaded = self.client.post("/api/v1/uploads", {"submission": submission["id"], "file": file}, format="multipart")
        self.assertEqual(uploaded.status_code, 201, uploaded.data)
        submitted = self.client.post(f"/api/v1/submissions/{submission['id']}", {"action": "submit"}, format="json")
        self.assertEqual(submitted.status_code, 200, submitted.data)

        # The purchaser cannot list, inspect, or download the sealed bid before opening.
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {purchaser['token']}")
        sealed_list = self.client.get("/api/v1/submissions")
        self.assertEqual(sealed_list.data["total"], 0)
        self.assertEqual(sealed_list.data["sealed_count"], 1)
        closed = self.client.patch(f"/api/v1/opportunities/{opportunity['id']}", {"action": "close"}, format="json")
        self.assertEqual(closed.status_code, 200, closed.data)
        listed = self.client.get(f"/api/v1/submissions?opportunity={opportunity['id']}")
        self.assertEqual(listed.data["total"], 1)
        opened = self.client.get(f"/api/v1/submissions/{submission['id']}")
        self.assertEqual(opened.status_code, 200)
        document_id = opened.data["data"]["documents"][0]["id"]
        download = self.client.get(f"/api/v1/documents/{document_id}/download")
        self.assertEqual(download.status_code, 200)
        self.assertIn(b"%PDF-", b"".join(download.streaming_content))
        download.close()

        self.assertEqual(self.client.post(f"/api/v1/submissions/{submission['id']}", {"action": "review"}, format="json").status_code, 200)
        clarification = self.client.post(f"/api/v1/submissions/{submission['id']}", {"action": "clarify", "message": "Please confirm the delivery schedule."}, format="json")
        self.assertEqual(clarification.status_code, 200, clarification.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {contractor['token']}")
        response = self.client.post(f"/api/v1/submissions/{submission['id']}", {"action": "resubmit", "message": "We confirm delivery within 30 days."}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {purchaser['token']}")
        evaluated = self.client.post(f"/api/v1/submissions/{submission['id']}", {"action": "evaluate", "score": 94, "note": "Meets the published requirements."}, format="json")
        self.assertEqual(evaluated.status_code, 200, evaluated.data)
        accepted = self.client.post(f"/api/v1/submissions/{submission['id']}", {"action": "accept"}, format="json")
        self.assertEqual(accepted.status_code, 200, accepted.data)
        award = self.client.post(f"/api/v1/opportunities/{opportunity['id']}/award", {"submission": submission["id"], "rationale": "Highest ranked compliant offer."}, format="json")
        self.assertEqual(award.status_code, 201, award.data)
        result = self.client.get(f"/api/v1/opportunities/{opportunity['id']}")
        self.assertEqual(result.data["data"]["state"], "Awarded")
        self.assertEqual(result.data["data"]["award_result"]["contractor"], contractor["organization"]["name"])

    def test_another_contractor_cannot_read_submission_or_document(self):
        purchaser = self.register("owner@example.test", "purchaser")
        self.verify(purchaser["organization"]["id"], purchaser["token"])
        created = self.client.post("/api/v1/opportunities", {
            "title": "Consulting services", "description": "Provide professional services.",
            "deadline": (timezone.now() + timedelta(days=1)).isoformat(),
        }, format="json")
        opportunity_id = created.data["data"]["id"]
        self.client.patch(f"/api/v1/opportunities/{opportunity_id}", {"action": "publish"}, format="json")
        first = self.register("first@example.test", "contractor")
        self.verify(first["organization"]["id"], first["token"])
        submission = self.client.post("/api/v1/submissions", {"opportunity": opportunity_id, "proposal": "Private proposal"}, format="json").data["data"]
        other = self.register("other@example.test", "contractor")
        self.assertNotEqual(first["organization"]["id"], other["organization"]["id"])
        denied = self.client.get(f"/api/v1/submissions/{submission['id']}")
        self.assertEqual(denied.status_code, 404)

    def test_invalid_deadline_transition_is_rejected(self):
        purchaser = self.register("buyer@example.test", "purchaser")
        self.verify(purchaser["organization"]["id"], purchaser["token"])
        created = self.client.post("/api/v1/opportunities", {
            "title": "Expired tender", "description": "This deadline is in the past.",
            "deadline": (timezone.now() - timedelta(minutes=1)).isoformat(),
        }, format="json")
        response = self.client.patch(f"/api/v1/opportunities/{created.data['data']['id']}", {"action": "publish"}, format="json")
        self.assertEqual(response.status_code, 400)

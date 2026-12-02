from rest_framework import serializers
from django.contrib.auth.models import User
from .models import Organization, Opportunity, Submission


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(min_length=4, max_length=128, write_only=True)
    name = serializers.CharField(max_length=150)
    organization = serializers.CharField(max_length=180)
    organization_kind = serializers.ChoiceField(choices=Organization.Kind.choices)
    registration_number = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_email(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value.lower()


class OpportunitySerializer(serializers.ModelSerializer):
    purchaser_name = serializers.CharField(source="purchaser.name", read_only=True)
    purchaser_id = serializers.IntegerField(read_only=True)
    purchaser_verified = serializers.BooleanField(source="purchaser.verified", read_only=True)
    documents = serializers.SerializerMethodField()
    award_result = serializers.SerializerMethodField()

    class Meta:
        model = Opportunity
        fields = ["id", "reference", "title", "description", "category", "requirements", "eligibility", "deadline", "state", "purchaser_name", "purchaser_id", "purchaser_verified", "documents", "award_result", "created_at", "updated_at"]
        read_only_fields = ["id", "reference", "state", "purchaser_name", "purchaser_id", "purchaser_verified", "documents", "award_result", "created_at", "updated_at"]

    def validate_requirements(self, value):
        if not isinstance(value, list) or any(not isinstance(item, str) or len(item) > 1000 for item in value):
            raise serializers.ValidationError("Requirements must be a list of text items (up to 1000 characters each).")
        return [item.strip() for item in value if item.strip()]

    def validate_eligibility(self, value):
        if not isinstance(value, list) or any(not isinstance(item, str) or len(item) > 1000 for item in value):
            raise serializers.ValidationError("Eligibility must be a list of text items (up to 1000 characters each).")
        return [item.strip() for item in value if item.strip()]

    def get_documents(self, obj):
        return [{"id": item.pk, "name": item.name, "size": item.size} for item in obj.documents.all()]

    def get_award_result(self, obj):
        if obj.state != Opportunity.State.AWARDED:
            return None
        award = getattr(obj, "award", None)
        if not award or not award.published_at:
            return None
        return {"contractor": award.submission.contractor.name, "rationale": award.rationale, "published_at": award.published_at}


class SubmissionSerializer(serializers.ModelSerializer):
    contractor_name = serializers.CharField(source="contractor.name", read_only=True)
    documents = serializers.SerializerMethodField()
    receipt = serializers.UUIDField(read_only=True)

    class Meta:
        model = Submission
        fields = ["id", "opportunity", "contractor_name", "state", "proposal", "price", "submitted_at", "receipt", "documents", "created_at", "updated_at"]
        read_only_fields = ["id", "opportunity", "contractor_name", "state", "submitted_at", "receipt", "documents", "created_at", "updated_at"]

    def get_documents(self, obj):
        return [{"id": item.pk, "name": item.name, "size": item.size} for item in obj.documents.all()]


class SubmissionCreateSerializer(serializers.Serializer):
    opportunity = serializers.IntegerField(min_value=1)
    proposal = serializers.CharField(max_length=12000, trim_whitespace=True)
    price = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False, allow_null=True)


class BidSerializer(serializers.Serializer):
    id = serializers.CharField(read_only=True)
    reference = serializers.CharField(max_length=180, trim_whitespace=True)
    title = serializers.CharField(max_length=180, trim_whitespace=True)
    department = serializers.CharField(max_length=180, trim_whitespace=True)
    deadline = serializers.DateField()
    status = serializers.CharField(read_only=True)
    vendors = serializers.IntegerField(read_only=True)
    updated = serializers.CharField(read_only=True)
    progress = serializers.IntegerField(read_only=True)
    documents = serializers.ListField(read_only=True)


class ReviewSerializer(serializers.Serializer):
    id = serializers.CharField(read_only=True)
    decision = serializers.ChoiceField(choices=["Compliant", "Non-compliant", "Request clarification"])
    note = serializers.CharField(max_length=4000, trim_whitespace=True, allow_blank=False)
    reviewer = serializers.CharField(read_only=True)
    createdAt = serializers.DateTimeField(read_only=True)


class DocumentSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    size = serializers.IntegerField(min_value=1)
    uploadedAt = serializers.DateTimeField()

from django.contrib import admin

from .models import (
    Encounter,
    LabAttachment,
    LabResult,
    Medication,
    Patient,
    RecordAuditEvent,
    StaffProfile,
)


class MedicationInline(admin.TabularInline):
    model = Medication
    extra = 0


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ("patient_number", "last_name", "first_name", "branch", "phone", "is_demo")
    list_filter = ("branch", "is_demo")
    search_fields = ("patient_number", "first_name", "last_name", "phone")
    readonly_fields = (
        "patient_number",
        "created_at",
        "updated_at",
        "created_by",
        "updated_by",
        "is_demo",
    )

    def save_model(self, request, obj, form, change):
        changed_fields = list(form.changed_data)
        if change:
            obj.updated_by = request.user
            action = RecordAuditEvent.Action.PATIENT_UPDATED
        else:
            obj.created_by = request.user
            obj.updated_by = request.user
            action = RecordAuditEvent.Action.PATIENT_CREATED
        super().save_model(request, obj, form, change)
        if not change or changed_fields:
            RecordAuditEvent.objects.create(
                patient=obj,
                actor=request.user,
                action=action,
                changed_fields=changed_fields,
            )


@admin.register(Encounter)
class EncounterAdmin(admin.ModelAdmin):
    list_display = ("patient", "visit_date", "branch", "clinician", "next_lab_check")
    list_filter = ("branch", "visit_date")
    inlines = (MedicationInline,)
    readonly_fields = (
        "created_at",
        "updated_at",
        "created_by",
        "updated_by",
    )

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        changed_fields = list(form.changed_data)
        if any(formset.has_changed() for formset in formsets):
            changed_fields.append("medicines")
        if not change or changed_fields:
            RecordAuditEvent.objects.create(
                patient=form.instance.patient,
                encounter=form.instance,
                actor=request.user,
                action=(
                    RecordAuditEvent.Action.ENCOUNTER_UPDATED
                    if change
                    else RecordAuditEvent.Action.ENCOUNTER_CREATED
                ),
                changed_fields=changed_fields,
            )


@admin.register(StaffProfile)
class StaffProfileAdmin(admin.ModelAdmin):
    list_display = ("display_name", "phone", "role", "user", "active")
    list_filter = ("role", "active")
    search_fields = ("display_name", "user__username", "user__email")


@admin.register(RecordAuditEvent)
class RecordAuditEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "patient", "action", "actor")
    list_filter = ("action", "created_at")
    search_fields = ("patient__patient_number", "actor__username")
    readonly_fields = (
        "patient",
        "encounter",
        "actor",
        "action",
        "changed_fields",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LabResult)
class LabResultAdmin(admin.ModelAdmin):
    list_display = ("patient", "collected_at", "test_name", "value", "unit")
    list_filter = ("collected_at",)
    search_fields = ("patient__patient_number", "test_name")


@admin.register(LabAttachment)
class LabAttachmentAdmin(admin.ModelAdmin):
    list_display = ("patient", "original_name", "uploaded_at")

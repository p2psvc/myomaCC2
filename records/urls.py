from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("doctors/", views.doctor_list, name="doctor_list"),
    path("doctors/new/", views.doctor_create, name="doctor_create"),
    path("doctors/<int:pk>/edit/", views.doctor_edit, name="doctor_edit"),
    path("account/profile/", views.account_profile, name="account_profile"),
    path("patients/", views.patient_list, name="patient_list"),
    path("patients/new/", views.patient_create, name="patient_create"),
    path("patients/<int:pk>/", views.patient_detail, name="patient_detail"),
    path("patients/<int:pk>/edit/", views.patient_edit, name="patient_edit"),
    path(
        "patients/<int:patient_pk>/encounters/new/",
        views.encounter_create,
        name="encounter_create",
    ),
    path(
        "patients/<int:patient_pk>/encounters/<int:pk>/edit/",
        views.encounter_edit,
        name="encounter_edit",
    ),
    path(
        "patients/<int:patient_pk>/encounters/<int:pk>/print/",
        views.encounter_print,
        name="encounter_print",
    ),
    path("patients/<int:pk>/labs/", views.lab_comparison, name="lab_comparison"),
    path(
        "patients/<int:pk>/labs/export.csv",
        views.lab_export,
        name="lab_export",
    ),
    path(
        "patients/<int:pk>/labs/export.xlsx",
        views.lab_export_xlsx,
        name="lab_export_xlsx",
    ),
    path(
        "patients/<int:pk>/labs/upload/",
        views.lab_upload,
        name="lab_upload",
    ),
    path(
        "attachments/<int:pk>/download/",
        views.attachment_download,
        name="attachment_download",
    ),
]

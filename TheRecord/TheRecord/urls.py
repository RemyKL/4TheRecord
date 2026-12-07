"""
URL configuration for TheRecord project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import include, path

from knowledge import views
from knowledge.accuracy_admin import response_accuracy
from knowledge.chat_views import profile_chat
from knowledge.knowledge_base_admin import knowledge_base_delete_document, knowledge_base_reset
from knowledge.mock_portal import patient_records

urlpatterns = [
    path("", views.home, name="home"),
    path("documents/", views.documents, name="documents"),
    path("documents/<int:source_id>/retry-index/", views.retry_document_index, name="retry_document_index"),
    path("knowledge-base/", knowledge_base_reset, name="knowledge_base_reset"),
    path(
        "knowledge-base/documents/<int:source_id>/delete/",
        knowledge_base_delete_document,
        name="knowledge_base_delete_document",
    ),
    path("upload/", views.upload_document, name="upload_document"),
    path("mock-portal/patients/<str:patient_id>/records/", patient_records, name="mock_portal_records"),
    path("care-profiles/select/", views.select_profile, name="select_profile"),
    path("care-profiles/<int:profile_id>/chat/", profile_chat, name="profile_chat"),
    path("accounts/", include("accounts.urls")),
    path("admin/response-accuracy/", admin.site.admin_view(response_accuracy), name="admin_response_accuracy"),
    path("admin/knowledge-base/", admin.site.admin_view(knowledge_base_reset), name="admin_knowledge_base"),
    path("admin/", admin.site.urls),
    path("logs/", include('log.urls')),
]

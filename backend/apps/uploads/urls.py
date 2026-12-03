from django.urls import path

from . import views

urlpatterns = [
    path('uploads/classes/<uuid:class_id>/files/', views.UploadFiles.as_view(), name='upload-files'),
    path('classes/<uuid:class_id>/documents', views.DocumentList.as_view(), name='document-list'),
    path('documents/<uuid:document_id>', views.DocumentDetail.as_view(), name='document-detail'),
    path('documents/<uuid:document_id>/status', views.DocumentStatus.as_view(), name='document-status'),
    path('documents/<uuid:document_id>/original', views.DocumentOriginal.as_view(), name='document-original'),
    path('documents/<uuid:document_id>/pages/<int:page>', views.DocumentPageImage.as_view(), name='document-page'),
    path('documents/<uuid:document_id>/audit', views.DocumentAudit.as_view(), name='document-audit'),
]

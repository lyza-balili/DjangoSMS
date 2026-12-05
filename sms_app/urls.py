from django.urls import path

from . import views

urlpatterns = [
    path('', views.send_view, name='send'),
    path('history/', views.history_view, name='history'),
    path('history/<int:pk>/check-status/', views.refresh_status_view, name='refresh_status'),
    path('history/check-status/', views.refresh_all_view, name='refresh_all'),
    path('contacts/', views.contacts_view, name='contacts'),
    path('contacts/<int:pk>/edit/', views.contact_edit_view, name='contact_edit'),
    path('contacts/<int:pk>/delete/', views.contact_delete_view, name='contact_delete'),
]

from django.urls import path

from . import views

urlpatterns = [
    path('', views.send_view, name='send'),
    path('history/', views.history_view, name='history'),
]

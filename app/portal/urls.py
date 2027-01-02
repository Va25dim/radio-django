from django.contrib import admin
from django.urls import path, re_path
from django.conf import settings
from django.views.static import serve
from club import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('spot/add/', views.add_spot, name='add_spot'),
    path('', views.index, name='index'),
    path('post/<int:pk>/', views.post_detail, name='post_detail'),
    path('page/<int:pk>/', views.page_detail, name='page_detail'),
    path('map/', views.rda_map, name='rda_map'),
    path('vote/<int:pk>/<str:action>/', views.vote_post, name='vote_post'),
    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    re_path(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT}),
]

from django.urls import path

from . import views

urlpatterns = [
    path('', views.home_view, name='home'),
    path('lang/<str:lang>/', views.set_language_view, name='set_language'),
    path('register/', views.register_view, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('sso/login/', views.sso_login_view, name='sso_login'),
    path('sso/callback/', views.sso_callback_view, name='sso_callback'),
    path('survey/', views.survey_view, name='survey'),
    path('feed/', views.feed_view, name='feed'),
    path('swipe/<int:candidate_id>/<str:action>/', views.swipe_view, name='swipe'),
    path('matches/', views.matches_list_view, name='matches_list'),
    path('matches/<int:pair_id>/', views.pair_detail_view, name='pair_detail'),
    path('matches/<int:pair_id>/confirm/', views.pair_confirm_view, name='pair_confirm'),
    path('matches/<int:pair_id>/cancel/', views.pair_cancel_view, name='pair_cancel'),
    path('status/', views.status_page_view, name='status_page'),
    # Admin custom dashboard & manajemen
    path('manage/', views.admin_dashboard_view, name='admin_dashboard'),
    path('manage/auto-match/', views.admin_auto_match_view, name='admin_auto_match'),
    path('manage/process-waitlist/', views.admin_process_waitlist_view, name='admin_process_waitlist'),
    path('manage/pairs/<int:pair_id>/assign/', views.admin_assign_room_view, name='admin_assign_room'),
    path('manage/pairs/<int:pair_id>/confirm/', views.admin_confirm_pair_view, name='admin_confirm_pair'),
    path('manage/pairs/<int:pair_id>/cancel/', views.admin_cancel_pair_view, name='admin_cancel_pair'),
    path('manage/room-types/', views.admin_room_types_view, name='admin_room_types'),
    path('manage/export-csv/', views.admin_export_csv_view, name='admin_export_csv'),
]

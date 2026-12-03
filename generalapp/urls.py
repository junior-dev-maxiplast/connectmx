from django.urls import path
from . import google_login, views

urlpatterns = [

    path('', views.index, name='index'),

    path('main/login/', views.loginPage, name='loginPage'),
    # Ficam sob /main/login/ para herdar a isenção do RequireLoginMiddleware.
    path('main/login/google/', google_login.google_login_start, name='googleLoginStart'),
    path('main/login/google/retorno/', google_login.google_login_callback, name='googleLoginCallback'),
    path('main/forgot-password/', views.forgotPasswordPage, name='forgotPasswordPage'),
    path('accounts/login/', views.loginPage, name='loginPage'),
    path('main/logout/', views.logoutPage, name='logoutPage'),
    path('main/create/user', views.createUser, name='createUser'),
    path('main/favoritos/alternar/', views.toggleFavoriteScreen, name='toggleFavoriteScreen'),

]

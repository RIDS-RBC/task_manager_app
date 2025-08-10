# # utils.py
# from django.core.mail import send_mail
# from django.conf import settings

# def notify_user(user, subject, message):
#     # Example: send email (you can expand for in-app notifications)
#     if user.email:
#         send_mail(
#             subject,
#             message,
#             settings.DEFAULT_FROM_EMAIL,
#             [user.email],
#             fail_silently=True,
#         )


from django.core.mail import send_mail
from django.conf import settings
from django.urls import reverse

def notify_user(user, subject, message):
    """Send email notification with login link"""
    try:
        # Build login URL using request META
        domain = "localhost:8000"  # Default for development
        protocol = "http"  # Default to http
        
        # Build login link
        login_url = f"{protocol}://{domain}{reverse('login')}"
        
        # Append login link to message
        full_message = f"{message}\n\nClick here to login: {login_url}"
        
        # Send email with enhanced message
        if user.email:
            success = send_mail(
                subject=subject,
                message=full_message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False,
            )
            print(f"Debug - Notification sent to {user.email} with login link")
            return success
            
        return False
        
    except Exception as e:
        print(f"Debug - Error sending notification: {str(e)}")
        return False
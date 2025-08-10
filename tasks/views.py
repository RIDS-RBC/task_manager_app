# Fixed imports section - add proper spacing and error handling

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.db.models import Q, Count
from django.utils import timezone
from django.core.paginator import Paginator
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.template.loader import get_template
from django.utils.dateparse import parse_datetime
from django.contrib.auth.views import (
    PasswordResetView, PasswordResetDoneView,
    PasswordResetConfirmView, PasswordResetCompleteView
)
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods
from .models import TaskAttachment, ProjectCollaboration
from .forms import TaskAttachmentForm
from .utils import notify_user
from django import template
from django.utils.html import strip_tags
import re

register = template.Library()
# External libraries with error handling
try:
    from xhtml2pdf import pisa
    import pdfkit
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    import xlsxwriter
    EXCEL_AVAILABLE = True
except ImportError:
    EXCEL_AVAILABLE = False

import json
import csv
import html
import os
import io
from datetime import datetime, timedelta

from django.conf import settings
from django.utils.html import strip_tags

# Local imports - Fixed spacing
from .models import (
    User, Task, Comment, Division, TaskHistory, 
    Project, ProjectFile, MainActivity, SubActivity, MainActivityFile, SubActivityFile
)
from .forms import (
    DivisionForm, TaskForm, CustomUserCreationForm, 
    CustomAuthenticationForm, TaskFilterForm, CommentForm, 
    TaskUpdateForm, UserManagementForm, ProjectForm, ProjectFileForm,
    MainActivityForm, SubActivityForm, MainActivityFileForm, SubActivityFileForm
)


def home(request):
    """Home page - redirect to dashboard if logged in, otherwise show login"""
    if request.user.is_authenticated:
        return redirect('dashboard')
    return redirect('login')


def login_view(request):
    """User login view"""
    if request.user.is_authenticated:
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = CustomAuthenticationForm(request, data=request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(username=username, password=password)
            if user is not None:
                if not user.is_active:
                    messages.warning(request, 'Your account is awaiting admin approval. Please try again later.')
                    return redirect('login')
                login(request, user)
                messages.success(request, f'Welcome back, {user.first_name}!')
                return redirect('dashboard')  
        else:
            messages.error(request, 'Invalid username or password.')
    else:
        form = CustomAuthenticationForm()
    
    return render(request, 'registration/login.html', {'form': form})


def register_view(request):
    """User registration view"""
    if request.user.is_authenticated:
        return redirect('dashboard')
    
    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, 'Registration successful! You can now log in.')
            return redirect('login')
        else:
            #messages.error(request, 'Please correct the errors below.')
            print("Form errors:", form.errors)
    else:
        form = CustomUserCreationForm()
    
    return render(request, 'registration/register.html', {'form': form})


def logout_view(request):
    """User logout view"""
    logout(request)
    messages.info(request, 'You have been logged out successfully.')
    return redirect('login')


@login_required
def dashboard(request):
    """Enhanced dashboard view with role-based content and collaborator support"""
    try:
        user = request.user
        user_role = getattr(user, 'role', 'user')
        user_division = getattr(user, 'division', None)

        # Debug prints
        print(f"Debug - Dashboard: User {user.username} with role {user_role}")

        # Base task queryset and project lists
        if user.is_super_admin():
            all_tasks = Task.objects.all()
            managed_projects = Project.objects.all()[:5]
            collaborator_projects = Project.objects.none()
        elif user.is_admin():
            if user_division:
                all_tasks = Task.objects.filter(division=user_division)
                managed_projects = Project.objects.filter(
                    Q(assigned_to_admin=user) | Q(division=user_division)
                ).distinct()[:5]
            else:
                all_tasks = Task.objects.none()
                managed_projects = Project.objects.none()
            collaborator_projects = Project.objects.none()
        elif user.role == 'collaborator':
            # FIXED: Show both tasks and collaborative projects for collaborators
            all_tasks = Task.objects.filter(
                Q(assigned_to=user) | Q(created_by=user)
            ).distinct()
            managed_projects = Project.objects.none()
            
            # FIXED: Get all projects where user is an active collaborator
            collaborator_projects = Project.objects.filter(
                collaborations__collaborator=user,
                collaborations__is_active=True
            ).distinct().select_related('division', 'assigned_to_admin')
            
            # Debug prints for collaborator projects
            print(f"Debug - Found {collaborator_projects.count()} collaborative projects")
            for proj in collaborator_projects:
                print(f"Debug - Collaborative project: {proj.title}")
        else:
            all_tasks = Task.objects.filter(assigned_to=user)
            managed_projects = Project.objects.none()
            collaborator_projects = Project.objects.none()

        # Task statistics
        total_tasks = all_tasks.count()
        pending_tasks = all_tasks.filter(status='pending').count()
        in_progress_tasks = all_tasks.filter(status='in_progress').count()
        completed_tasks = all_tasks.filter(status='completed').count()
        
        try:
            overdue_tasks_qs = all_tasks.filter(
                due_date__lt=timezone.now(),
                status__in=['pending', 'in_progress']
            )
            overdue_tasks = overdue_tasks_qs.count()
        except Exception:
            overdue_tasks = 0
            overdue_tasks_qs = Task.objects.none()

        # --- Overdue Task Email Notification Logic (only for assigned user/collaborator, once per session) ---
        if user.role in ['user', 'collab_user']:
            notified_task_ids = request.session.get('notified_overdue_tasks', [])
            for task in overdue_tasks_qs.exclude(id__in=notified_task_ids):
                if task.assigned_to.filter(id=user.id).exists():
                    notify_user(
                        user,
                        subject=f"Task Overdue: {task.title}",
                        message=(
                            f"Dear {user.get_full_name() or user.username},\n\n"
                            f"The following task assigned to you is overdue:\n"
                            f"Task: {task.title}\n"
                            f"Due Date: {task.due_date}\n\n"
                            "Please take immediate action.\n\n"
                            "Best regards,\nTask Manager"
                        )
                    )
                    notified_task_ids.append(task.id)
            request.session['notified_overdue_tasks'] = notified_task_ids
        # --- End Overdue Notification Logic ---

        # Recent tasks and personal tasks
        recent_tasks = all_tasks.select_related(
            'created_by', 'division', 'project'
        ).prefetch_related('assigned_to').order_by('-created_at')[:5]
        
        my_tasks = Task.objects.filter(
            assigned_to=user
        ).select_related('project').prefetch_related('assigned_to').order_by('-created_at')[:5]

        context = {
            'total_tasks': total_tasks,
            'pending_tasks': pending_tasks,
            'in_progress_tasks': in_progress_tasks,
            'completed_tasks': completed_tasks,
            'overdue_tasks': overdue_tasks,
            'recent_tasks': recent_tasks,
            'my_tasks': my_tasks,
            'managed_projects': managed_projects,
            'collaborator_projects': collaborator_projects,
            'user_role': user_role,
            'is_collaborator': user.role == 'collaborator',
            'user_division': user_division,
            'user_organization': user.organization if not user_division else None,  # <-- Add this line
        }

        return render(request, 'tasks/dashboard.html', context)

    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Dashboard error for user {request.user}: {str(e)}")
        messages.error(request, 'An error occurred loading the dashboard. Please contact support.')
        return redirect('home')
       
@login_required
def task_list(request):
    """Task list view with collaborator support"""
    user = request.user

    try:
        # Base queryset with proper prefetch
        if user.is_admin():
            if user.is_super_admin():
                tasks = Task.objects.all()
            else:
                tasks = Task.objects.filter(division=user.division)
        elif user.role == 'collaborator':
            # Show tasks created by or assigned to collaborator
            tasks = Task.objects.filter(
                Q(created_by=user) | 
                Q(assigned_to=user) |
                Q(sub_activity__main_activity__project__collaborations__collaborator=user,
                  sub_activity__main_activity__project__collaborations__is_active=True)
            ).distinct()
        else:
            tasks = Task.objects.filter(assigned_to=user)

        # Apply search filter if provided
        search_query = request.GET.get('search', '')
        if search_query:
            tasks = tasks.filter(
                Q(title__icontains=search_query) |
                Q(description__icontains=search_query) |
                Q(status__icontains=search_query)
            )

        # Apply status filter if provided
        status_filter = request.GET.get('status')
        if status_filter:
            tasks = tasks.filter(status=status_filter)

        # Apply project filter if provided
        project = None
        project_id = request.GET.get('project')
        if project_id:
            tasks = tasks.filter(project_id=project_id)
            project = Project.objects.get(id=project_id)

        # Order tasks by most recent first
        tasks = tasks.order_by('-created_at')

        # Add pagination
        paginator = Paginator(tasks, 10)  # Show 10 tasks per page
        page_number = request.GET.get('page', 1)
        try:
            page_obj = paginator.page(page_number)
        except:
            page_obj = paginator.page(1)

        # Create filter form
        filter_form = TaskFilterForm(request.GET)

        context = {
            'page_obj': page_obj,
            'filter_form': filter_form,
            'search_query': search_query,
            'project': project,
            'is_collaborator': user.role == 'collaborator'
        }

        return render(request, 'tasks/task_list.html', context)
        
    except Exception as e:
        logger.error(f"Task list error for user {request.user} ({user.role} {user.first_name}): {str(e)}")
        messages.error(request, f'An error occurred loading tasks: {str(e)}')
        return redirect('dashboard')

@login_required
@require_POST
def delete_attachment(request, attachment_id):
    """Delete a task attachment"""
    try:
        attachment = get_object_or_404(TaskAttachment, id=attachment_id)
        task = attachment.task
        
        # Check permissions
        if not (request.user.is_admin() or request.user == attachment.uploaded_by):
            return JsonResponse({
                'success': False,
                'error': 'Permission denied'
            }, status=403)

        # Store filename for message
        filename = attachment.filename

        # Delete file from storage
        if attachment.file:
            attachment.file.delete()
        
        # Delete database record
        attachment.delete()

        # Create history entry
        TaskHistory.objects.create(
            task=task,
            user=request.user,
            action='Attachment deleted',
            new_value=f'File "{filename}" was deleted'
        )

        return JsonResponse({
            'success': True,
            'message': f'File "{filename}" deleted successfully'
        })

    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)
        
from .forms import TaskAttachmentForm

#task creation
    
@login_required
def task_create(request, project_id=None):
    """Create task with enhanced permissions for all roles"""
    try:
        user = request.user
        project = None if not project_id else get_object_or_404(Project, id=project_id)
        
        # Check if user is collaborator with permission
        is_collaborator = False
        if project and user.role == 'collaborator':
            is_collaborator = project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()

        # Allow task creation for all roles
        if request.method == "POST":
            form = TaskForm(request.POST, request.FILES, user=user, project=project)
            if form.is_valid():
                task = form.save(commit=False)
                task.created_by = user

                # Set project and division if in project context
                if project:
                    task.project = project
                    task.division = project.division
                # Handle division for non-project tasks
                elif user.is_admin():
                    task.division = user.division
                else:
                    # For collaborators/collab_users without project, use the assigned admin's division
                    assigned_admin = form.cleaned_data.get('assigned_to').filter(role__in=['admin', 'super_admin']).first()
                    if assigned_admin and assigned_admin.division:
                        task.division = assigned_admin.division
                    else:
                        # Default to first active division if no admin assigned
                        task.division = Division.objects.filter(is_active=True).first()

                task.save()
                form.save_m2m()
                # Notify assigned users
                for assignee in task.assigned_to.all():
                    notify_user(
                        assignee,
                        subject=f"Task Assignment: {task.title}",
                        message=(
                            f"Dear {assignee.get_full_name() or assignee.username},\n\n"
                            f"{user.get_full_name() or user.username} has assigned you to:\n\n"
                            f"Task: {task.title}\n"
                            #f"Project: {project.title}\n"
                            # f"Sub-Activity: {sub_activity.title}\n"
                            # f"Main Activity: {main_activity.title}\n"
                            #f"Division: {project.division}\n\n"
                            
                            "Your role is crucial for the successful completion of this task.\n"
                            "The team counts on your expertise and commitment.\n\n"
                            "Please log in to the Task Manager to review the task details and begin your work.\n\n"
                            "Best regards,\n"
                            f"{user.get_full_name() or user.username}\n"
                            
                        )
                    )
                # Handle file attachments
                for f in request.FILES.getlist('files'):
                    TaskAttachment.objects.create(
                        task=task,
                        file=f,
                        filename=f.name,
                        uploaded_by=user,
                        file_size=f.size,
                        file_type=f.name.split('.')[-1].lower()
                    )

                messages.success(request, f"Task '{task.title}' created successfully!")
                return redirect('task_detail', task_id=task.id)
        else:
            form = TaskForm(user=user, project=project)

        context = {
            'form': form,
            'project': project,
            'is_collaborator': is_collaborator,
            'title': f'Create Task in {project.title}' if project else 'Create Task',
            'user_role': user.role,
            'can_assign_tasks': user.is_admin() or user.role in ['collaborator', 'collab_user']
        }
        return render(request, 'tasks/task_form.html', context)

    except Exception as e:
        print(f"Debug - Error in task_create: {str(e)}")
        messages.error(request, f"Error creating task: {str(e)}")
        if project:
            return redirect('project_detail', project_id=project.id)
        return redirect('task_list')

#view task details
@login_required
def task_detail(request, task_id):
    """View task details with creator-specific permissions and file/comment handling"""
    try:
        task = get_object_or_404(Task, id=task_id)
        user = request.user

        # Check if user is creator
        is_creator = task.created_by == user

        # Check if user is collaborator
        is_collaborator = False
        if user.role == 'collaborator' and task.project:
            is_collaborator = task.project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()

        # Handle POST requests for both files and comments
        if request.method == 'POST':
            if 'upload_task_file' in request.POST:
                # Handle file upload
                file_form = TaskAttachmentForm(request.POST, request.FILES)
                if file_form.is_valid() and request.FILES.get('file'):
                    file_instance = file_form.save(commit=False)
                    file_instance.task = task
                    file_instance.uploaded_by = user
                    file_instance.filename = file_instance.file.name
                    file_instance.file_size = file_instance.file.size
                    file_instance.file_type = file_instance.file.name.split('.')[-1].lower()
                    file_instance.save()
                    
                    # Log the file upload in task history
                    TaskHistory.objects.create(
                        task=task,
                        user=user,
                        action='File uploaded',
                        new_value=file_instance.filename
                    )
                    
                    messages.success(request, "File uploaded successfully!")
                    return redirect('task_detail', task_id=task.id)
                else:
                    messages.error(request, "Please select a valid file to upload.")
                    
            elif 'add_comment' in request.POST:
                # Handle comment submission including replies
                parent_id = request.POST.get('parent_id')
                comment_form = CommentForm(request.POST, user=user)
                if comment_form.is_valid():
                    comment = comment_form.save(commit=False)
                    comment.task = task
                    comment.user = user
                    
                    # Handle parent comment if this is a reply
                    if parent_id:
                        try:
                            parent_comment = Comment.objects.get(id=parent_id, task=task)
                            comment.parent = parent_comment
                        except Comment.DoesNotExist:
                            messages.error(request, "Parent comment not found.")
                            return redirect('task_detail', task_id=task.id)
                    
                    comment.save()
                    
                    # Log the comment in task history
                    action = 'Reply added' if parent_id else 'Comment added'
                    TaskHistory.objects.create(
                        task=task,
                        user=user,
                        action=action,
                        new_value=comment.content[:100] + '...' if len(comment.content) > 100 else comment.content
                    )
                    
                    messages.success(request, "Comment added successfully!")
                    return redirect('task_detail', task_id=task.id)
                else:
                    messages.error(request, "Please enter a valid comment.")
        else:
            file_form = TaskAttachmentForm()
            comment_form = CommentForm(user=user)

        # Get comments with proper hierarchy
        comments = task.comments.filter(parent=None).order_by('-created_at')

        context = {
            'task': task,
            'is_creator': is_creator,
            'is_collaborator': is_collaborator,
            'user_can_edit': is_creator or user.is_super_admin(),
            'user_can_delete': is_creator or user.is_super_admin(),
            'user_is_assigned': task.is_assigned_to_user(user),
            'user_can_update_status': task.is_assigned_to_user(user) or is_creator,
            'can_add_attachments': task.is_assigned_to_user(user) or is_creator,
            'can_add_comments': True,  # Everyone can comment
            'file_form': file_form,
            'comment_form': comment_form,
            'comments': comments,
            'attachments': task.attachments.all().order_by('-uploaded_at'),
            'history': task.history.all().order_by('-timestamp')[:10],  # Changed from created_at to timestamp
            #'user_division': user.division,
            #'user_organization': user.organization if not user.division else None,
        }
        return render(request, 'tasks/task_detail.html', context)

    except Exception as e:
        print(f"Debug - Error in task_detail: {str(e)}")
        messages.error(request, f"Error loading task: {str(e)}")
        return redirect('task_list')

#edit tasks
@login_required
def task_edit(request, task_id):
    """Edit task with collaborator support"""
    task = get_object_or_404(Task, id=task_id)
    user = request.user
    project = task.project

    # Check if user is collaborator with permission
    is_collaborator = False
    if project and user.role == 'collaborator':
        is_collaborator = project.collaborations.filter(
            collaborator=user, 
            is_active=True
        ).exists()

    if not (user.is_admin() or 
            (is_collaborator and task.created_by == user) or
            task.assigned_to.filter(id=user.id).exists()):
        messages.error(request, "You don't have permission to edit this task.")
        return redirect('task_detail', task_id=task.id)

    if request.method == 'POST':
        form = TaskForm(request.POST, instance=task, user=user, project=project)
        if form.is_valid():
            task = form.save()
            messages.success(request, 'Task updated successfully!')
            return redirect('task_detail', task_id=task.id)
    else:
        form = TaskForm(instance=task, user=user, project=project)

    context = {
        'form': form,
        'task': task,
        'project': project,
        'is_collaborator': is_collaborator,
        'title': 'Edit Task'
    }
    return render(request, 'tasks/task_form.html', context)

#delete task
@login_required
def task_delete(request, task_id):
    """Delete task with collaborator support"""
    task = get_object_or_404(Task, id=task_id)
    user = request.user
    project = task.project

    # Check if user is collaborator with permission
    is_collaborator = False
    if project and user.role == 'collaborator':
        is_collaborator = project.collaborations.filter(
            collaborator=user, 
            is_active=True
        ).exists()

    if not (user.is_admin() or (is_collaborator and task.created_by == user)):
        messages.error(request, "You don't have permission to delete this task.")
        return redirect('task_detail', task_id=task.id)

    try:
        task_title = task.title
        task.delete()
        messages.success(request, f'Task "{task_title}" deleted successfully.')
        return redirect('project_detail' if project else 'task_list', 
                      project_id=project.id if project else None)
    except Exception as e:
        logger.error(f"Task delete error for user {request.user}: {str(e)}")
        messages.error(request, f'Error deleting task: {str(e)}')
        return redirect('task_detail', task_id=task.id)
    
#extend deadline by task_creator only
@login_required
@require_POST
def extend_deadline(request, task_id):
    """
    Allow only the task creator to extend the deadline (due_date) via AJAX.
    Expects JSON: { "due_date": "YYYY-MM-DDTHH:MM" }
    """
    try:
        task = get_object_or_404(Task, id=task_id)
        user = request.user

        # Only the creator can extend the deadline
        if user != task.created_by:
            return JsonResponse({'success': False, 'error': 'Only the task creator can extend the deadline.'}, status=403)

        data = json.loads(request.body)
        due_date_str = data.get('due_date')
        if not due_date_str:
            return JsonResponse({'success': False, 'error': 'No due date provided.'}, status=400)

        # Parse the new due date
        new_due_date = parse_datetime(due_date_str)
        if not new_due_date:
            return JsonResponse({'success': False, 'error': 'Invalid date format.'}, status=400)

        # Update and save
        old_due_date = task.due_date
        task.due_date = new_due_date
        task.save()

        # Optionally, add to task history
        TaskHistory.objects.create(
            task=task,
            user=user,
            action='Deadline extended',
            old_value=str(old_due_date),
            new_value=str(new_due_date)
        )

        return JsonResponse({'success': True, 'new_due_date': new_due_date.strftime('%Y-%m-%d %H:%M')})

    except Task.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Task not found.'}, status=404)
    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Error extending deadline for task {task_id} by user {request.user}: {str(e)}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)
    
@login_required
def add_task_attachment(request, task_id):
    task = get_object_or_404(Task, id=task_id)
    if request.method == 'POST':
        form = TaskAttachmentForm(request.POST, request.FILES)
        if form.is_valid():
            attachment = form.save(commit=False)
            attachment.task = task
            attachment.uploaded_by = request.user
            attachment.filename = attachment.file.name
            attachment.file_size = attachment.file.size
            attachment.file_type = attachment.file.name.split('.')[-1].lower()
            attachment.save()
            messages.success(request, "File uploaded successfully!")
            return redirect('task_detail', task_id=task.id)
    else:
        form = TaskAttachmentForm()
    return render(request, 'tasks/add_task_attachment.html', {'form': form, 'task': task})
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse

#upload_and_complete view(file upload and task completion)
@login_required
@csrf_exempt  # Only if you have CSRF issues with FormData; otherwise, remove this
def upload_and_complete(request, task_id):
    if request.method == 'POST':
        task = get_object_or_404(Task, id=task_id)
        user = request.user

        # Permission check
        if not user.is_admin() and not task.is_assigned_to_user(user):
            return JsonResponse({'success': False, 'error': 'Permission denied'})

        uploaded_file = request.FILES.get('file')
        if not uploaded_file:
            return JsonResponse({'success': False, 'error': 'No file uploaded.'})

        # Save the attachment
        TaskAttachment.objects.create(
            task=task,
            file=uploaded_file,
            filename=uploaded_file.name,
            uploaded_by=user,
            file_size=uploaded_file.size,
            file_type=uploaded_file.name.split('.')[-1].lower()
        )

        # Mark as completed
        old_status = task.status
        task.status = 'completed'
        task.save()

        TaskHistory.objects.create(
            task=task,
            user=user,
            action='Status changed',
            old_value=old_status,
            new_value='completed'
        )

        return JsonResponse({'success': True})

    return JsonResponse({'success': False, 'error': 'Invalid request method.'})

#search users for @mentions
@login_required
def search_users(request):
    """API endpoint to search users for @mentions"""
    query = request.GET.get('q', '').strip()
    if len(query) < 2:
        return JsonResponse({'users': []})
    
    try:
        # Get users based on current user's access
        if request.user.is_super_admin():
            users = User.objects.filter(is_active=True)
        elif request.user.is_admin():
            users = User.objects.filter(
                Q(division=request.user.division) | 
                Q(role='collaborator'),
                is_active=True
            )
        else:
            # For regular users and collaborators, show users from their projects
            project_ids = request.user.assigned_tasks.values_list(
                'project_id', flat=True
            ).distinct()
            users = User.objects.filter(
                Q(assigned_tasks__project_id__in=project_ids) |
                Q(created_tasks__project_id__in=project_ids),
                is_active=True
            ).distinct()

        # Search users
        users = users.filter(
            Q(username__icontains=query) |
            Q(email__icontains=query) |
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query)
        ).distinct()[:5]

        # Format response
        user_list = [{
            'id': user.id,
            'username': user.username,
            'name': user.get_full_name() or user.username,
            'email': user.email
        } for user in users]

        print(f"Debug - Found {len(user_list)} users matching '{query}'")
        return JsonResponse({'users': user_list})

    except Exception as e:
        print(f"Debug - Error in search_users: {str(e)}")
        return JsonResponse({
            'error': 'An error occurred while searching users',
            'detail': str(e)
        }, status=500)

@login_required
@require_POST
def task_update_status(request, task_id):
    """Update task status via AJAX - always prompt for file before completion"""
    try:
        task = get_object_or_404(Task, id=task_id)
        user = request.user

        # Permission check
        if not user.is_admin() and not task.is_assigned_to_user(user):
            return JsonResponse({'success': False, 'error': 'Permission denied'})

        data = json.loads(request.body)
        old_status = task.status
        new_status = data.get('status')
        actual_hours = data.get('actual_hours')

        # Always prompt for file when marking as completed
        if new_status == 'completed':
            no_file = data.get('no_file', False)
            if not no_file:
                return JsonResponse({
                    'success': False,
                    'needs_file_upload': True,
                    'message': 'Please upload a file before marking this task as completed.'
                })

        # Proceed with status update if not completed
        if new_status in dict(Task.STATUS_CHOICES):
            task.status = new_status
            if actual_hours:
                task.actual_hours = actual_hours
            task.save()

            TaskHistory.objects.create(
                task=task,
                user=user,
                action='Status changed',
                old_value=old_status,
                new_value=new_status
            )

            return JsonResponse({'success': True})
        else:
            return JsonResponse({'success': False, 'error': 'Invalid status'})

    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})
    


from datetime import datetime
from django.utils.timezone import now

@login_required
def user_management(request):
    """Enhanced user management with role-based access control and pagination"""
    if not request.user.is_admin():
        messages.error(request, 'You do not have permission to access this page.')
        return redirect('dashboard')

    try:
        # Improved page number handling
        page = request.GET.get('page', '1')
        try:
            page_number = max(1, int(page))  # Ensure page is at least 1
        except (ValueError, TypeError):
            page_number = 1  # Default to first page on invalid input

        # Base queryset with role-based filtering
        if request.user.is_super_admin():
            users = User.objects.all()
        else:
            users = User.objects.filter(
                division=request.user.division
            ).exclude(
                role='super_admin'
            )

        # Apply search filter
        search_query = request.GET.get('search', '')
        if search_query:
            users = users.filter(
                Q(username__icontains=search_query) |
                Q(first_name__icontains=search_query) |
                Q(last_name__icontains=search_query) |
                Q(email__icontains=search_query)
            )

        # Order users
        users = users.order_by('-date_joined')

        # Calculate statistics
        total_users = users.count()
        admin_count = users.filter(role='admin').count()
        active_users_count = users.filter(is_active=True).count()
        
        now_date = timezone.now()
        new_users_this_month = users.filter(
            date_joined__year=now_date.year,
            date_joined__month=now_date.month
        ).count()

        # Improved pagination handling
        paginator = Paginator(users, 10)  # Show 10 users per page
        try:
            page_obj = paginator.page(page_number)
        except EmptyPage:
            # If page is out of range, deliver last page
            page_obj = paginator.page(paginator.num_pages)

        context = {
            'page_obj': page_obj,
            'search_query': search_query,
            'total_users': total_users,
            'admin_count': admin_count,
            'new_users_this_month': new_users_this_month,
            'active_users_count': active_users_count,
            'user_can_see_all': request.user.is_super_admin(),
            # Pagination context
            'has_other_pages': page_obj.has_other_pages(),
            'current_page': page_number,
            'total_pages': paginator.num_pages,
            'page_range': paginator.get_elided_page_range(page_number, on_each_side=2, on_ends=1)
        }

        return render(request, 'tasks/user_management.html', context)

    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"User management error for user {request.user}: {str(e)}")
        messages.error(request, 'An error occurred while loading the users page.')
        return redirect('dashboard')


@login_required
def user_edit(request, user_id):
    """Enhanced user edit with role-based protection and organization support"""
    if not request.user.is_admin():
        messages.error(request, 'You do not have permission to access this page.')
        return redirect('dashboard')
    
    user_to_edit = get_object_or_404(User, id=user_id)
    
    # CRITICAL SECURITY CHECK
    if not request.user.is_super_admin():
        # Regular admin restrictions
        if user_to_edit.division != request.user.division:
            messages.error(request, 'You can only edit users in your division.')
            return redirect('user_management')
        
        if user_to_edit.role == 'super_admin':
            messages.error(request, 'You do not have permission to edit this user.')
            return redirect('user_management')
    
    if request.method == 'POST':
        form = UserManagementForm(request.POST, instance=user_to_edit, user=request.user)
        if form.is_valid():
            try:
                # Store old values for comparison
                old_role = user_to_edit.role
                old_division = user_to_edit.division
                old_organization = user_to_edit.organization
                
                # Get the organization value from POST data
                new_organization = request.POST.get('organization', '')
                
                user = form.save(commit=False)
                user.role = form.cleaned_data['role']
                
                # Clear division for collaborator roles
                if user.role in ['collaborator', 'collab_user']:
                    user.division = None
                
                # Set organization explicitly
                user.organization = new_organization
                
                user.save()
                form.save_m2m()
                
                # Create success message
                changes = []
                if old_role != user.role:
                    changes.append(f"role to {user.get_role_display()}")
                if old_division != user.division:
                    changes.append(f"division to {user.division or 'None'}")
                if old_organization != user.organization:
                    changes.append(f"organization to {user.organization or 'None'}")

                if changes:
                    changes_text = " and ".join(changes)
                    messages.success(request, f'Updated {user_to_edit.username}\'s {changes_text}!')
                else:
                    messages.success(request, f'User {user_to_edit.username} updated successfully!')

                return redirect('user_management')

            except Exception as e:
                print(f"Debug - Error saving user: {str(e)}")
                messages.error(request, f'Error updating user: {str(e)}')
    else:
        form = UserManagementForm(instance=user_to_edit, user=request.user)
    
    return render(request, 'tasks/user_form.html', {
        'form': form,
        'user_to_edit': user_to_edit,
        'is_super_admin': request.user.is_super_admin()
    })

# Reporting Views
from django.http import HttpResponse
from django.db.models import Q, Count, Avg
from datetime import datetime, timedelta
import xlsxwriter
import io
from django.utils import timezone

@login_required
def reports_dashboard(request):
    """Reports dashboard with enhanced collaborator support and filters"""
    try:
        user = request.user
        
        # Base queryset with optimized joins
        tasks = Task.objects.select_related(
            'created_by', 
            'division', 
            'project'
        ).prefetch_related(
            'assigned_to',
            'comments'
        )

        # Role-based filtering
        if user.is_super_admin():
            tasks = tasks.all()
        elif user.is_admin():
            tasks = tasks.filter(division=user.division) if user.division else tasks.none()
        elif user.role == 'collaborator':
            tasks = tasks.filter(
                Q(created_by=user) |
                Q(assigned_to=user) |
                Q(project__collaborations__collaborator=user,
                  project__collaborations__is_active=True)
            ).distinct()
        else:
            tasks = tasks.filter(
                Q(assigned_to=user) | 
                Q(created_by=user)
            ).distinct()

        # Calculate statistics - ADDED THESE
        total_tasks = tasks.count()
        completed_tasks = tasks.filter(status='completed').count()
        pending_tasks = tasks.filter(status='pending').count()
        in_progress_tasks = tasks.filter(status='in_progress').count()
        overdue_tasks = tasks.filter(
            due_date__lt=timezone.now(),
            status__in=['pending', 'in_progress']
        ).count()

        # Calculate average completion time
        completed_tasks_with_time = tasks.filter(
            status='completed',
            completed_at__isnull=False
        )
        
        avg_completion_time = None
        if completed_tasks_with_time.exists():
            total_hours = sum(
                (task.completed_at - task.created_at).total_seconds() / 3600
                for task in completed_tasks_with_time
                if task.completed_at and task.created_at
            )
            avg_completion_time = total_hours / completed_tasks_with_time.count()

        # Recent activity (last 30 days)
        thirty_days_ago = timezone.now() - timedelta(days=30)
        recent_tasks_count = tasks.filter(created_at__gte=thirty_days_ago).count()

        # Get available divisions - FIXED THIS SECTION
        if user.is_super_admin():
            divisions = Division.objects.filter(is_active=True)
        elif user.is_admin():
            divisions = Division.objects.filter(id=user.division.id, is_active=True)
        else:
            division_ids = tasks.values_list('division_id', flat=True).distinct()
            divisions = Division.objects.filter(id__in=division_ids, is_active=True)

        # Get available projects - Based on tasks
        if user.is_super_admin():
            projects = Project.objects.all()
        elif user.is_admin():
            projects = Project.objects.filter(division=user.division)
        else:
            project_ids = tasks.values_list('project_id', flat=True).distinct()
            projects = Project.objects.filter(id__in=project_ids)

        context = {
            'total_tasks': total_tasks,
            'completed_tasks': completed_tasks,
            'pending_tasks': pending_tasks,
            'in_progress_tasks': in_progress_tasks,
            'overdue_tasks': overdue_tasks,
            'avg_completion_time': avg_completion_time,
            'recent_tasks_count': recent_tasks_count,
            
            # Filter options - FIXED
            'divisions': divisions,
            'projects': projects,
            
            # Selected filter values
            'date_from': request.GET.get('date_from'),
            'date_to': request.GET.get('date_to'),
            'selected_division': request.GET.get('division'),
            'selected_statuses': request.GET.getlist('status'),
            'selected_project': request.GET.get('project'),
            'selected_assigned_to': request.GET.get('assigned_to'),
            
            # User context
            'is_collaborator': user.role == 'collaborator',
            'user_role': user.role,
            'can_export': user.is_admin() or user.role == 'collaborator'
        }
        
        return render(request, 'tasks/reports.html', context)

    except Exception as e:
        print(f"Debug - Error in reports_dashboard: {str(e)}")
        messages.error(request, f"Error generating report: {str(e)}")
        return redirect('dashboard')


@register.filter(name='clean_description')
def clean_description(value):
    """Clean HTML tags and entities from text"""
    if not value:
        return ""
    
    # First strip HTML tags
    cleaned = strip_tags(value)
    
    # Replace HTML entities
    entities = {
        '&rsquo;': "'",
        '&lsquo;': "'",
        '&ndash;': "-",
        '&mdash;': "-",
        '&nbsp;': " ",
        '&quot;': '"',
        '&ldquo;': '"',
        '&rdquo;': '"',
        '&amp;': '&',
        '&#39;': "'",
        '&hellip;': "...",
        '&gt;': ">",
        '&lt;': "<",
        '&deg;': "°"
    }
    
    for entity, replacement in entities.items():
        cleaned = cleaned.replace(entity, replacement)
    
    # Remove multiple spaces and normalize newlines
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip()

def clean_html(value):
    """Clean HTML content and entities"""
    if not value:
        return ""
    # First strip HTML tags
    cleaned = strip_tags(value)
    # Replace common HTML entities
    entities = {
        '&rsquo;': "'",
        '&lsquo;': "'",
        '&ndash;': "-",
        '&mdash;': "-",
        '&nbsp;': " ",
        '&quot;': '"',
        '&ldquo;': '"',
        '&rdquo;': '"',
        '&amp;': '&',
        '&#39;': "'",
        '&hellip;': "..."
    }
    for entity, replacement in entities.items():
        cleaned = cleaned.replace(entity, replacement)
    # Remove multiple spaces and newlines
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip()

@login_required
def export_tasks_excel(request):
    """Export filtered tasks to Excel format with comment support."""
    try:
        # Get filters
        date_from = request.GET.get('date_from')
        date_to = request.GET.get('date_to')
        division_id = request.GET.get('division')
        selected_statuses = request.GET.getlist('status')  # CHANGED: multiple statuses
        project_id = request.GET.get('project')
        assigned_to = request.GET.get('assigned_to')

        # Queryset with proper prefetch for M2M and comments
        tasks = Task.objects.select_related('created_by', 'division', 'project').prefetch_related('assigned_to', 'comments__user')

        # Role-based filter
        if request.user.role == 'user':
            tasks = tasks.filter(Q(assigned_to=request.user) | Q(created_by=request.user)).distinct()
        elif request.user.role == 'admin':
            if request.user.division:
                tasks = tasks.filter(division=request.user.division)
            else:
                tasks = tasks.none()

        # Apply filters
        if date_from:
            try:
                tasks = tasks.filter(created_at__date__gte=datetime.strptime(date_from, '%Y-%m-%d').date())
            except ValueError:
                pass
        if date_to:
            try:
                tasks = tasks.filter(created_at__date__lte=datetime.strptime(date_to, '%Y-%m-%d').date())
            except ValueError:
                pass
        if division_id:
            tasks = tasks.filter(division_id=division_id)
        
        # CHANGED: Apply multiple status filters
        if selected_statuses:
            tasks = tasks.filter(status__in=selected_statuses)
        
        # Apply project filter
        if project_id:
            if project_id == 'no_project':
                tasks = tasks.filter(project__isnull=True)
            else:
                tasks = tasks.filter(project_id=project_id)
        
        if assigned_to:
            tasks = tasks.filter(assigned_to_id=assigned_to)

        # Check if xlsxwriter is available
        if not EXCEL_AVAILABLE:
            messages.error(request, 'Excel export is not available. Please contact administrator.')
            return redirect('reports')

        # Prepare Excel workbook
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True, 'remove_timezone': True})
        tasks_sheet = workbook.add_worksheet('Tasks')
        summary_sheet = workbook.add_worksheet('Summary')

        # Formats
        header_format = workbook.add_format({'bold': True, 'bg_color': '#4f46e5', 'font_color': 'white', 'border': 1})
        cell_format = workbook.add_format({'border': 1, 'text_wrap': True})
        date_format = workbook.add_format({'border': 1, 'num_format': 'yyyy-mm-dd hh:mm'})
        comment_format = workbook.add_format({'border': 1, 'text_wrap': True, 'bg_color': '#f0f9ff'})

        # Headers - UPDATED: Comments instead of Created Date
        tasks_headers = [
            'ID', 'Title', 'Description', 'Status', 'Project', 'Division',
            'Created By', 'Assigned To', 'Team Size', 'Due Date',
            'Latest Comment', 'Estimated Hours', 'Actual Hours'
        ]
        for col, header in enumerate(tasks_headers):
            tasks_sheet.write(0, col, header, header_format)

        # Data rows
        for row, task in enumerate(tasks.order_by('-created_at'), 1):
            try:
                # Clean description
                cleaned_description = html.unescape(strip_tags(task.description or ''))
                
                # Get assignees safely
                assignees = task.assigned_to.all()
                if assignees.exists():
                    assignee_names = ", ".join([
                        user.get_full_name() or user.username 
                        for user in assignees
                    ])
                    team_size = assignees.count()
                else:
                    assignee_names = 'Unassigned'
                    team_size = 0

                # Get latest comment for in_progress tasks
                latest_comment_text = ''
                if task.status == 'in_progress':
                    latest_comment = task.comments.filter(is_internal=False).order_by('-created_at').first()
                    if latest_comment:
                        comment_user = latest_comment.user.get_full_name() or latest_comment.user.username
                        comment_content = html.unescape(strip_tags(latest_comment.content))
                        latest_comment_text = f"{comment_user}: {comment_content[:200]}..."
                    else:
                        latest_comment_text = 'No comments yet'
                elif task.status in ['completed', 'pending', 'cancelled']:
                    latest_comment_text = '-'

                # Write row data
                tasks_sheet.write(row, 0, task.id, cell_format)
                tasks_sheet.write(row, 1, task.title, cell_format)
                tasks_sheet.write(row, 2, cleaned_description[:500] + '...' if len(cleaned_description) > 500 else cleaned_description, cell_format)
                tasks_sheet.write(row, 3, task.get_status_display(), cell_format)
                tasks_sheet.write(row, 4, task.project.title if task.project else 'Individual Task', cell_format)
                tasks_sheet.write(row, 5, task.division.name if task.division else 'N/A', cell_format)
                tasks_sheet.write(row, 6, task.created_by.get_full_name() if task.created_by else 'N/A', cell_format)
                tasks_sheet.write(row, 7, assignee_names, cell_format)
                tasks_sheet.write(row, 8, team_size, cell_format)
                tasks_sheet.write(row, 9, task.due_date if task.due_date else 'N/A', date_format)
                tasks_sheet.write(row, 10, latest_comment_text, comment_format if task.status == 'in_progress' else cell_format)
                tasks_sheet.write(row, 11, task.estimated_hours if task.estimated_hours else 'N/A', cell_format)
                tasks_sheet.write(row, 12, task.actual_hours if task.actual_hours else 'N/A', cell_format)
                
            except Exception as e:
                print(f"Error processing task {task.id}: {e}")
                continue

        # Column widths - UPDATED: Adjusted for comment column
        column_widths = [8, 30, 50, 12, 25, 15, 20, 30, 10, 18, 40, 15, 15]
        for col, width in enumerate(column_widths):
            tasks_sheet.set_column(col, col, width)

        # Summary Sheet
        summary_data = [
            ['Metric', 'Value'],
            ['Total Tasks', tasks.count()],
            ['Completed Tasks', tasks.filter(status='completed').count()],
            ['Pending Tasks', tasks.filter(status='pending').count()],
            ['In Progress Tasks', tasks.filter(status='in_progress').count()],
            ['Overdue Tasks', tasks.filter(due_date__lt=timezone.now(), status__in=['pending', 'in_progress']).count()],
        ]
        
        for row, (metric, value) in enumerate(summary_data):
            if row == 0:
                summary_sheet.write(row, 0, metric, header_format)
                summary_sheet.write(row, 1, value, header_format)
            else:
                summary_sheet.write(row, 0, metric, cell_format)
                summary_sheet.write(row, 1, value, cell_format)

        summary_sheet.set_column('A:A', 20)
        summary_sheet.set_column('B:B', 15)

        workbook.close()
        output.seek(0)

        # Response
        response = HttpResponse(
            output.read(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        filename = f'tasks_report_{timezone.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        response['Content-Disposition'] = f'attachment; filename="{filename}"'

        return response
        
    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Excel export error: {str(e)}")
        
        messages.error(request, f'Error generating Excel report: {str(e)}')
        return redirect('reports')
        
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse

# Replace/add these views in your views.py

from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404
import logging

logger = logging.getLogger(__name__)

@login_required
@require_POST  
def toggle_user_status(request, user_id):
    """Toggle user active status via AJAX - IMPROVED VERSION"""
    try:
        # Check if current user is admin
        if not request.user.is_admin():
            return JsonResponse({
                'success': False, 
                'message': 'You do not have permission to perform this action.'
            }, status=403)

        # Get the user to toggle
        user_to_toggle = get_object_or_404(User, id=user_id)

        # Prevent user from deactivating themselves
        if user_to_toggle == request.user:
            return JsonResponse({
                'success': False, 
                'message': 'You cannot deactivate yourself.'
            }, status=400)

        # Security check: Regular admins cannot toggle super admins
        if not request.user.is_super_admin() and user_to_toggle.role == 'super_admin':
            return JsonResponse({
                'success': False, 
                'message': 'You do not have permission to modify this user.'
            }, status=403)

        # Security check: Regular admins can only toggle users in their division
        if not request.user.is_super_admin():
            if user_to_toggle.division != request.user.division:
                return JsonResponse({
                    'success': False, 
                    'message': 'You can only manage users in your division.'
                }, status=403)

        # Store old status for logging
        old_status = user_to_toggle.is_active
        
        # Toggle the status
        user_to_toggle.is_active = not old_status
        user_to_toggle.save(update_fields=['is_active'])  # Only update the specific field

        # Prepare response message
        action = "activated" if user_to_toggle.is_active else "deactivated"
        message = f'User "{user_to_toggle.get_full_name() or user_to_toggle.username}" has been {action} successfully.'

        # Log the action
        logger.info(f'User {request.user.username} {action} user {user_to_toggle.username}')

        return JsonResponse({
            'success': True,
            'new_status': user_to_toggle.is_active,
            'message': message,
            'user_id': user_to_toggle.id,
            'action': action
        })

    except User.DoesNotExist:
        logger.warning(f'Attempt to toggle non-existent user {user_id} by {request.user.username}')
        return JsonResponse({
            'success': False, 
            'message': 'User not found.'
        }, status=404)
    
    except Exception as e:
        # Log the detailed error
        logger.error(f'Error toggling user status for user {user_id} by {request.user.username}: {str(e)}', exc_info=True)
        
        return JsonResponse({
            'success': False, 
            'message': f'An error occurred: {str(e)}'
        }, status=500)


@login_required
@require_POST
def delete_user(request, user_id):
    """Delete user via AJAX - NEW FUNCTION"""
    try:
        # Check if current user is admin
        if not request.user.is_admin():
            return JsonResponse({
                'success': False, 
                'message': 'You do not have permission to perform this action.'
            }, status=403)

        # Get the user to delete
        user_to_delete = get_object_or_404(User, id=user_id)

        # Prevent user from deleting themselves
        if user_to_delete == request.user:
            return JsonResponse({
                'success': False, 
                'message': 'You cannot delete yourself.'
            }, status=400)

        # Security check: Regular admins cannot delete super admins
        if not request.user.is_super_admin() and user_to_delete.role == 'super_admin':
            return JsonResponse({
                'success': False, 
                'message': 'You do not have permission to delete this user.'
            }, status=403)

        # Security check: Regular admins can only delete users in their division
        if not request.user.is_super_admin():
            if user_to_delete.division != request.user.division:
                return JsonResponse({
                    'success': False, 
                    'message': 'You can only manage users in your division.'
                }, status=403)

        # Store user info for response
        user_name = user_to_delete.get_full_name() or user_to_delete.username
        username = user_to_delete.username

        # Check if user has any tasks assigned (optional warning)
        assigned_tasks_count = user_to_delete.assigned_tasks.count()
        created_tasks_count = user_to_delete.created_tasks.count()

        # Delete the user
        user_to_delete.delete()

        # Log the action
        logger.info(f'User {request.user.username} deleted user {username}')

        message = f'User "{user_name}" has been deleted successfully.'
        if assigned_tasks_count > 0 or created_tasks_count > 0:
            message += f' ({assigned_tasks_count} assigned tasks and {created_tasks_count} created tasks were also affected.)'

        return JsonResponse({
            'success': True,
            'message': message,
            'user_id': user_id,
            'deleted_user': user_name
        })

    except User.DoesNotExist:
        logger.warning(f'Attempt to delete non-existent user {user_id} by {request.user.username}')
        return JsonResponse({
            'success': False, 
            'message': 'User not found.'
        }, status=404)
    
    except Exception as e:
        # Log the detailed error
        logger.error(f'Error deleting user {user_id} by {request.user.username}: {str(e)}', exc_info=True)
        
        return JsonResponse({
            'success': False, 
            'message': f'An error occurred while deleting user: {str(e)}'
        }, status=500)
    
def division_list(request):
    divisions = Division.objects.all()
    return render(request, 'divisions/division_list.html', {'divisions': divisions})

def create_division(request):
    if request.method == 'POST':
        form = DivisionForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Division created successfully.")
            return redirect('division_list')
    else:
        form = DivisionForm()
    return render(request, 'divisions/division_form.html', {'form': form, 'title': 'Create Division'})

def edit_division(request, pk):
    division = get_object_or_404(Division, pk=pk)
    if request.method == 'POST':
        form = DivisionForm(request.POST, instance=division)
        if form.is_valid():
            form.save()
            messages.success(request, "Division updated successfully.")
            return redirect('division_list')
    else:
        form = DivisionForm(instance=division)
    return render(request, 'divisions/division_form.html', {'form': form, 'title': 'Edit Division'})

def delete_division(request, pk):
    division = get_object_or_404(Division, pk=pk)
    if request.method == 'POST':
        division.delete()
        messages.success(request, "Division deleted successfully.")
        return redirect('division_list')
    return render(request, 'divisions/division_confirm_delete.html', {'division': division})

#clean filter
from .templatetags.task_filters import clean_description  # Add this import
@login_required
def export_tasks_pdf(request):
    """Export filtered tasks to PDF format with comment support"""
    try:
        # Check if PDF libraries are available
        if not PDF_AVAILABLE:
            messages.error(request, 'PDF export is not available. Please contact administrator.')
            return redirect('reports')

        # Extract filters
        date_from = request.GET.get('date_from')
        date_to = request.GET.get('date_to')
        division_id = request.GET.get('division')
        selected_statuses = request.GET.getlist('status')  # CHANGED: multiple statuses
        project_id = request.GET.get('project')
        assigned_to = request.GET.get('assigned_to')

        # Base queryset with proper relationships and comments
        tasks_qs = Task.objects.select_related('created_by', 'division', 'project').prefetch_related('assigned_to', 'comments__user')

        # Role-based filtering
        if request.user.role == 'user':
            tasks_qs = tasks_qs.filter(Q(assigned_to=request.user) | Q(created_by=request.user)).distinct()
        elif request.user.role == 'admin':
            if request.user.division:
                tasks_qs = tasks_qs.filter(division=request.user.division)
            else:
                tasks_qs = tasks_qs.none()

        # Apply filters with error handling
        try:
            if date_from:
                tasks_qs = tasks_qs.filter(created_at__date__gte=datetime.strptime(date_from, '%Y-%m-%d').date())
            if date_to:
                tasks_qs = tasks_qs.filter(created_at__date__lte=datetime.strptime(date_to, '%Y-%m-%d').date())
        except ValueError as e:
            messages.error(request, f'Invalid date format: {str(e)}')
            return redirect('reports')

        if division_id:
            tasks_qs = tasks_qs.filter(division_id=division_id)
        
        # CHANGED: Apply multiple status filters
        if selected_statuses:
            tasks_qs = tasks_qs.filter(status__in=selected_statuses)
        
        # Apply project filter
        if project_id:
            if project_id == 'no_project':
                tasks_qs = tasks_qs.filter(project__isnull=True)
            else:
                tasks_qs = tasks_qs.filter(project_id=project_id)
        
        if assigned_to:
            tasks_qs = tasks_qs.filter(assigned_to_id=assigned_to)

        # Convert queryset to list AFTER filtering
        tasks = list(tasks_qs.order_by('-created_at'))

        # Process tasks for template
        collaborative_count = 0
        total_assignees = 0
        
        for task in tasks:
            try:
                # Clean description using the clean_html filter
                task.description_clean = clean_description(task.description)
                
                # Get assignees and calculate stats
                assignees = list(task.assigned_to.all())
                task.assignee_count = len(assignees)
                total_assignees += task.assignee_count
                
                # Check if collaborative (more than 1 assignee)
                task.is_collaborative = task.assignee_count > 1
                if task.is_collaborative:
                    collaborative_count += 1
                
                # Prepare assignee names
                if assignees:
                    task.assignee_names = ", ".join([
                        user.get_full_name() or user.username 
                        for user in assignees
                    ])
                else:
                    task.assignee_names = "Unassigned"
                
                # ADDED: Get latest comment for in_progress tasks
                if task.status == 'in_progress':
                    latest_comment = task.comments.filter(is_internal=False).order_by('-created_at').first()
                    task.latest_comment = latest_comment
                else:
                    task.latest_comment = None
                    
            except Exception as e:
                print(f"Error processing task {task.id}: {e}")
                # Set safe defaults
                task.description_clean = "Error loading description"
                task.assignee_names = "Error loading assignees"
                task.assignee_count = 0
                task.is_collaborative = False
                task.latest_comment = None

        # Get division and project information
        selected_division_obj = None
        if division_id:
            try:
                selected_division_obj = Division.objects.get(id=division_id)
            except Division.DoesNotExist:
                pass

        selected_project_obj = None
        if project_id and project_id != 'no_project':
            try:
                selected_project_obj = Project.objects.get(id=project_id)
            except Project.DoesNotExist:
                pass

        # Prepare logo path with better error handling
        logo_path = None
        try:
            static_logo_path = os.path.join(settings.STATIC_ROOT or settings.BASE_DIR, 'static', 'images', 'logo.png')
            if os.path.exists(static_logo_path):
                logo_path = f'file:///{static_logo_path.replace(os.sep, "/")}'
            else:
                base_logo_path = os.path.join(settings.BASE_DIR, 'static', 'images', 'logo.png')
                if os.path.exists(base_logo_path):
                    logo_path = f'file:///{base_logo_path.replace(os.sep, "/")}'
                else:
                    logo_path = None
        except Exception as e:
            print(f"Logo path error: {e}")
            logo_path = None

        # Render HTML template
        template = get_template('tasks/pdf_template.html')
        context = {
            'tasks': tasks,
            'generated_at': timezone.now(),
            'logo_path': logo_path,
            'user': request.user,
            'divisions': Division.objects.all(),
            'projects': Project.objects.all(),
            'selected_division': division_id,
            'selected_division_obj': selected_division_obj,
            'selected_project': project_id,
            'selected_project_obj': selected_project_obj,
            'selected_statuses': selected_statuses,
            'date_from': date_from,
            'date_to': date_to,
            'selected_assigned_to': assigned_to,
            'collaborative_count': collaborative_count,
            'total_assignees': total_assignees,
            'clean_description': clean_html,  # Add the cleaning function
        }
        
        rendered_html = template.render(context)

        # PDF generation with error handling
        try:
            if hasattr(settings, 'WKHTMLTOPDF_PATH') and settings.WKHTMLTOPDF_PATH:
                config = pdfkit.configuration(wkhtmltopdf=settings.WKHTMLTOPDF_PATH)
            else:
                config = None
                
            options = {
                'enable-local-file-access': None,
                'encoding': 'UTF-8',
                'quiet': '',
                'no-outline': None,
                'margin-top': '0.75in',
                'margin-right': '0.75in',
                'margin-bottom': '0.75in',
                'margin-left': '0.75in',
            }

            pdf = pdfkit.from_string(rendered_html, False, options=options, configuration=config)

        except Exception as pdf_error:
            print(f"PDF generation error: {pdf_error}")
            messages.error(request, f'Error generating PDF: {str(pdf_error)}')
            return redirect('reports')

        # Return response
        response = HttpResponse(pdf, content_type='application/pdf')
        filename = f'tasks_report_{timezone.now().strftime("%Y%m%d_%H%M%S")}.pdf'
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response

    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"PDF export error: {str(e)}")
        
        messages.error(request, f'Error generating PDF report: {str(e)}')
        return redirect('reports')


@login_required
def delete_task(request, task_id):
    """Delete task - FIXED with proper error handling"""
    try:
        task = get_object_or_404(Task, id=task_id)

        if not request.user.is_admin() and task.created_by != request.user:
            messages.error(request, 'You do not have permission to delete this task.')
            return redirect('task_detail', task_id=task.id)

        task_title = task.title
        project = task.project
        task.delete()
        
        messages.success(request, f'Task "{task_title}" deleted successfully.')
        
        # Redirect to project if task was part of a project, otherwise to task list
        if project:
            return redirect('project_detail', project_id=project.id)
        return redirect('task_list')
        
    except Exception as e:
        # Log the error for debugging
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Task delete error for user {request.user}, task {task_id}: {str(e)}")
        
        messages.error(request, f'An error occurred deleting the task: {str(e)}')
        return redirect('task_list')
    
class CustomPasswordResetView(PasswordResetView):
    template_name = 'registration/password_reset_form.html'
    email_template_name = 'registration/password_reset_email.html'
    #subject_template_name = 'registration/password_reset_subject.txt'
    success_url = reverse_lazy('password_reset_done')

class CustomPasswordResetDoneView(PasswordResetDoneView):
    template_name = 'registration/password_reset_done.html'

class CustomPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = 'registration/password_reset_confirm.html'
    success_url = reverse_lazy('password_reset_complete')

class CustomPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = 'registration/password_reset_complete.html'

from django.db.models import Q, Count
from django.core.paginator import Paginator

@login_required
def project_list(request):
    """List projects based on user role and access permissions"""
    user = request.user
     
    try:
        # Get base queryset based on user role
        if user.is_super_admin():
            projects = Project.objects.all()
        elif user.is_admin():
            projects = Project.objects.filter(
                Q(assigned_to_admin=user) | Q(division=user.division)
            ).distinct()
        elif user.role == 'collaborator':
            projects = Project.objects.filter(
                collaborations__collaborator=user,
                collaborations__is_active=True
            ).distinct()
        else:
            projects = Project.objects.filter(
                tasks__assigned_to=user
            ).distinct()

        # Apply search filter
        search_query = request.GET.get("search")
        if search_query:
            projects = projects.filter(
                Q(title__icontains=search_query) |
                Q(description__icontains=search_query) |
                Q(assigned_to_admin__username__icontains=search_query) |
                Q(assigned_to_admin__first_name__icontains=search_query) |
                Q(assigned_to_admin__last_name__icontains=search_query) |
                Q(division__name__icontains=search_query)
            ).distinct()

        # Optimize queryset with annotations and select_related
        projects = projects.annotate(
            main_activities_count=Count('main_activities', distinct=True),
            sub_activities_count=Count('main_activities__sub_activities', distinct=True),
        ).select_related(
            'division', 
            'assigned_to_admin'
        ).prefetch_related(
            'tasks__assigned_to',
            'collaborations'
        )

        # Pagination - 9 items for 3x3 grid
        paginator = Paginator(projects, 9)
        page_number = request.GET.get("page", 1)
        try:
            page_obj = paginator.page(page_number)
        except (PageNotAnInteger, EmptyPage):
            page_obj = paginator.page(1)

        # Add project statistics for each project in the current page
        for project in page_obj:
            all_tasks = project.tasks.all()
            project.total_tasks = all_tasks.count()
            project.completed_tasks = all_tasks.filter(status='completed').count()
            if not user.is_super_admin():
                project.my_tasks = all_tasks.filter(assigned_to=user).count()
            else:
                project.my_tasks = 0
            project.progress = project.get_progress_percentage()

        context = {
            "page_obj": page_obj,
            "search_query": search_query,
            "user_role": user.role,
            "total_projects": projects.count(),
            "current_page": int(page_number),
            "has_other_pages": page_obj.has_other_pages(),
            "pages_range": paginator.get_elided_page_range(
                number=int(page_number),
                on_each_side=2,
                on_ends=1
            )
        }
        return render(request, "tasks/project_list.html", context)

    except Exception as e:
        print(f"Debug - Error in project_list: {str(e)}")
        messages.error(request, f"Error loading projects: {str(e)}")
        return redirect("dashboard")
    
@login_required
def project_create(request):
    """Create a new project (Super Admin only)"""
    if not request.user.is_super_admin():
        messages.error(request, "You do not have permission to create projects.")
        return redirect("project_list")

    if request.method == "POST":
        try:
            form = ProjectForm(request.POST, user=request.user)
            if form.is_valid():
                project = form.save(commit=False)
                project.created_by = request.user
                # Explicitly set status if not provided
                if not project.status:
                    project.status = 'planning'  
                project.save()
                # Notify assigned admin if set
                if project.assigned_to_admin:
    
                    notify_user(
                        project.assigned_to_admin,
                        subject=f"Project Admin Assignment: {project.title}",
                        message=(
                            f"Dear {project.assigned_to_admin.get_full_name() or project.assigned_to_admin.username},\n\n"
                            f"{request.user.get_full_name() or request.user.username} has assigned you as the Project Administrator for:\n\n"
                            f"Project: {project.title}\n"
                            f"Division: {project.division}\n"
                            "Your responsibilities as Project Administrator include:\n"
                            "• Overseeing project activities and milestones\n"
                            "• Managing team collaboration and performance\n"
                            "• Monitoring project progress and deliverables\n"
                            "• Ensuring timely completion of project goals\n\n"
                            "Your expertise and leadership will be crucial for the success of this project.\n"
                            "The team is waiting for you. Break a leg!\n\n"
                            "Please log in to the Task Manager to review the project details and begin your administrative duties.\n\n"
                            "Best regards,\n"
                            f"{request.user.get_full_name()}\n"
                            # f"{request.user.role.replace('_', ' ').title()}"
                        )
                    )
                # Log project creation
                print(f"Project created with status: {project.status}")
                
                messages.success(request, f"Project '{project.title}' created successfully!")
                return redirect("project_detail", project_id=project.id)
            else:
                # Debug print for form errors
                print("Form errors:", form.errors)
                
                for field_name, field_errors in form.errors.items():
                    for error in field_errors:
                        if field_name == '__all__':
                            messages.error(request, f"Form error: {error}")
                        else:
                            field_label = form.fields.get(field_name, {}).label or field_name
                            messages.error(request, f"{field_label}: {error}")
                            
        except Exception as e:
            messages.error(request, f"Error creating project: {str(e)}")
            print(f"Project creation error: {str(e)}")
            
    else:
        form = ProjectForm(user=request.user)
        # Debug print for initial form data
        print("Initial form fields:", form.fields)

    return render(request, "tasks/project_form.html", {
        "form": form, 
        "title": "Create Project"
    })
    
#project details
@login_required
def project_detail(request, project_id):
    """Enhanced project detail view with collaboration support"""
    try:
        project = get_object_or_404(Project, id=project_id)
        user = request.user
        print(f"Debug - Loading project detail for: {project.title}")
        print(f"Debug - Current user: {user.username} (role: {user.role})")

        # Permission flags
        can_view = False
        can_edit = False
        can_create_activities = False
        can_manage_files = False
        is_project_admin = False
        is_collaborator = False

        # Determine permissions based on user role
        if user.is_super_admin():
            can_view = can_edit = can_create_activities = can_manage_files = True
        elif user.is_admin():
            if project.assigned_to_admin == user:
                can_view = can_edit = can_create_activities = can_manage_files = True
                is_project_admin = True
            elif project.division == user.division:
                can_view = can_create_activities = can_manage_files = True
        elif user.role == 'collaborator':
            # Check if user is a collaborator for this project
            if project.collaborations.filter(collaborator=user, is_active=True).exists():
                can_view = can_create_activities = can_manage_files = True
                is_collaborator = True
        elif project.tasks.filter(assigned_to=user).exists():
            can_view = True

        if not can_view:
            messages.error(request, "You don't have permission to view this project.")
            return redirect("project_list")

        # Get available collaborators (users with collaborator role who aren't already assigned)
        available_collaborators = User.objects.filter(
            role='collaborator',
            is_active=True
        ).exclude(
            project_collaborations__project=project,
            project_collaborations__is_active=True
        ).order_by('first_name', 'last_name')

        print(f"Debug - Available collaborators count: {available_collaborators.count()}")
        for collab in available_collaborators:
            print(f"Debug - Available collaborator: {collab.username}")

        # Get project activities and files
        main_activities = project.main_activities.all().order_by('-created_at')
        files = project.files.all().order_by('-uploaded_at')

        # For collaborators, show only their tasks (assigned or created)
        if is_collaborator:
            tasks = project.tasks.filter(Q(assigned_to=user) | Q(created_by=user)).order_by('-created_at')
        else:
            tasks = project.tasks.all().order_by('-created_at')

        # Calculate statistics
        total_tasks = tasks.count()
        completed_tasks = tasks.filter(status='completed').count()
        pending_tasks = tasks.filter(status='pending').count()
        in_progress_tasks = tasks.filter(status='in_progress').count()
        overdue_tasks = tasks.filter(
            due_date__lt=timezone.now(),
            status__in=['pending', 'in_progress']
        ).count()

        # Activity statistics
        main_activities_count = main_activities.count()
        sub_activities_count = SubActivity.objects.filter(
            main_activity__project=project
        ).count()

        # Get team members (including collaborator users if applicable)
        team_members = list(project.get_team_members())
        if is_collaborator:
            collab_team = list(User.objects.filter(
                role='collab_user',
                is_active=True
            ))
            # Merge lists and remove duplicates by user id
            team_members = {u.id: u for u in team_members + collab_team}.values()

        # Handle file upload
        if request.method == "POST" and "upload_project_file" in request.POST:
            print("Debug - Processing file upload")  # Debug print
            file_form = ProjectFileForm(request.POST, request.FILES)
            if file_form.is_valid():
                print("Debug - Form is valid")  # Debug print
                file = request.FILES.get('file')  # Get the actual file
                if file:  # Check if file exists
                    try:
                        file_instance = file_form.save(commit=False)
                        file_instance.project = project
                        file_instance.uploaded_by = user
                        file_instance.filename = file.name
                        file_instance.file_size = file.size
                        file_instance.file_type = file.name.split('.')[-1].lower()
                        file_instance.file = file  # Assign the file
                        file_instance.save()
                        
                        print(f"Debug - File saved: {file_instance.filename}")  # Debug print
                        messages.success(request, "File uploaded successfully!")
                        return redirect('project_detail', project_id=project.id)
                    except Exception as e:
                        print(f"Debug - File upload error: {str(e)}")  # Debug print
                        messages.error(request, f"Error uploading file: {str(e)}")
                else:
                    print("Debug - No file found in request")  # Debug print
                    messages.error(request, "No file was uploaded")
            else:
                print(f"Debug - Form errors: {file_form.errors}")  # Debug print
                messages.error(request, "Invalid form submission")
        else:
            file_form = ProjectFileForm()

        context = {
            "project": project,
            'available_collaborators': available_collaborators,
            "main_activities": main_activities,
            "tasks": tasks,
            "files": files,
            "file_form": file_form,
            "team_members": team_members,

            # Permission flags
            "can_edit": can_edit,
            "can_create_activities": can_create_activities,
            "can_manage_files": can_manage_files,
            "is_project_admin": is_project_admin,
            "is_collaborator": is_collaborator,

            # Statistics
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "pending_tasks": pending_tasks,
            "in_progress_tasks": in_progress_tasks,
            "overdue_tasks": overdue_tasks,
            "main_activities_count": main_activities_count,
            "sub_activities_count": sub_activities_count,
            "progress_percentage": project.get_progress_percentage(),

            # User role flags
            "user_is_admin": user.is_admin(),
            "user_is_super_admin": user.is_super_admin(),

            # Collaborator specific
            "collaborators": project.get_collaborators() if is_project_admin else None,
        }
        return render(request, "tasks/project_detail.html", context)

    except Exception as e:
        print(f"Debug - Error in project_detail: {str(e)}")
        messages.error(request, f"Error loading project: {str(e)}")
        return redirect("project_list")


@login_required
def project_edit(request, project_id):
    """Edit project details (Super Admin or assigned Admin)"""
    try:
        project = get_object_or_404(Project, id=project_id)

        if not (request.user.is_super_admin() or (request.user.is_admin() and project.assigned_to_admin == request.user)):
            messages.error(request, "You do not have permission to edit this project.")
            return redirect("project_detail", project_id=project.id)
        old_admin = project.assigned_to_admin
        if request.method == "POST":
            form = ProjectForm(request.POST, instance=project, user=request.user)
            if form.is_valid():
                form.save()
        
                messages.success(request, "Project updated successfully!")
                return redirect("project_detail", project_id=project.id)
            else:
                messages.error(request, "Please correct the errors below.")
        else:
            form = ProjectForm(instance=project, user=request.user)

        return render(request, "tasks/project_form.html", {"form": form, "title": "Edit Project", "project": project})
        
    except Exception as e:
        messages.error(request, f"Error editing project: {str(e)}")
        return redirect("project_list")

@login_required
def assign_collaborator(request, project_id): 
    """Allow assigned admin to add a collaborator to their project"""
    try:
        # Get project and add debug print
        project = get_object_or_404(Project, id=project_id)
        print(f"Debug - Project: {project.title}")
        user = request.user
        print(f"Debug - Current user: {user.username} (role: {user.role})")

        # Only the assigned admin can assign collaborators
        if user != project.assigned_to_admin:
            print(f"Debug - Permission denied: User {user.username} is not the project admin")
            messages.error(request, "Only the assigned admin can add collaborators to this project.")
            return redirect('project_detail', project_id=project_id)

        if request.method == 'POST':
            collaborator_id = request.POST.get('collaborator')
            print(f"Debug - Received collaborator_id: {collaborator_id}")

            if collaborator_id:
                # Get the collaborator and verify their role
                collaborator = User.objects.filter(
                    id=collaborator_id,
                    role='collaborator',
                    is_active=True
                ).first()
                
                print(f"Debug - Found collaborator: {collaborator.username if collaborator else 'None'}")

                if collaborator:
                    # Check if collaboration already exists
                    collaboration, created = ProjectCollaboration.objects.get_or_create(
                        project=project,
                        collaborator=collaborator,
                        defaults={'created_by': user}
                    )
                if created or (not collaboration.is_active):
                    # Send notification to new collaborator
                    notify_user(
                        project.assigned_to_admin,
                        subject=f"Project Admin Assignment: {project.title}",
                        message=(
                            f"Dear {project.assigned_to_admin.get_full_name() or project.assigned_to_admin.username},\n\n"
                            f"{request.user.get_full_name() or request.user.username} has assigned you as the Project Collaborator for:\n\n"
                            f"Project: {project.title}\n"
                            f"Division: {project.division}\n\n"
                            "Your responsibilities as Project collaborator include:\n"
                            "• Overseeing project activities and milestones\n"
                            "• Managing team collaboration and performance\n"
                            "• Monitoring project progress\n"
                            "• Ensuring timely completion of goals\n\n"
                            "Your collaborative expertise will be crucial for the success of this project.\n"
                            "The team is waiting for you. Break a leg!\n\n"
                            "Please log in to the Task Manager to review the project details and begin your duties.\n\n"
                            "Best regards,\n"
                            f"{request.user.get_full_name()}\n"
                            # f"{request.user.role.replace('_', ' ').title()}"
                        )
                    )
                    if created:
                        print(f"Debug - Created new collaboration for {collaborator.username}")
                        messages.success(request, f"Collaborator {collaborator.get_full_name()} assigned successfully!")
                    else:
                        print(f"Debug - Collaboration already existed for {collaborator.username}")
                        if not collaboration.is_active:
                            collaboration.is_active = True
                            collaboration.save()
                            messages.success(request, f"Collaborator {collaborator.get_full_name()} reactivated!")
                        else:
                            messages.info(request, f"{collaborator.get_full_name()} is already a collaborator on this project.")
                else:
                    print("Debug - No valid collaborator found")
                    messages.error(request, "Selected user is not an active collaborator.")
            else:
                print("Debug - No collaborator_id provided")
                messages.error(request, "Please select a collaborator.")

            return redirect('project_detail', project_id=project_id)

    except Exception as e:
        print(f"Debug - Error in assign_collaborator: {str(e)}")
        messages.error(request, f"Error assigning collaborator: {str(e)}")
        return redirect('project_detail', project_id=project_id)
    
    
@login_required
@require_POST
def project_delete(request, project_id):
    """Delete a project (Super Admin only)"""
    if not request.user.is_super_admin():
        messages.error(request, "You do not have permission to delete projects.")
        return redirect("project_list")

    try:
        project = get_object_or_404(Project, id=project_id)
        project_title = project.title
        project.delete()
        messages.success(request, f"Project '{project_title}' deleted successfully!")
    except Exception as e:
        messages.error(request, f"Error deleting project: {str(e)}")
    
    return redirect("project_list")


@login_required
@require_POST
def project_file_delete(request, file_id):
    """Delete a project file (Super Admin or project creator)"""
    try:
        project_file = get_object_or_404(ProjectFile, id=file_id)
        user = request.user

        if not (user.is_super_admin() or project_file.project.created_by == user):
            messages.error(request, "You do not have permission to delete this file.")
            return redirect("project_detail", project_id=project_file.project.id)

        project_id = project_file.project.id
        filename = project_file.filename
        project_file.delete()
        messages.success(request, f"File '{filename}' deleted successfully!")
        return redirect("project_detail", project_id=project_id)
        
    except Exception as e:
        messages.error(request, f"Error deleting file: {str(e)}")
        return redirect("project_list")


@login_required
def get_division_admins(request):
    """AJAX view to get admins for a specific division"""
    if not request.user.is_super_admin():
        return JsonResponse({'error': 'Unauthorized'}, status=403)
    
    division_id = request.GET.get('division_id')
    if not division_id:
        return JsonResponse({'admins': []})
    
    try:
        admins = User.objects.filter(
            division_id=division_id,
            role__in=['admin', 'super_admin'],
            is_active=True
        ).values('id', 'username', 'first_name', 'last_name')
        
        admin_list = [
            {
                'id': admin['id'],
                'name': f"{admin['first_name']} {admin['last_name']} ({admin['username']})" 
                       if admin['first_name'] and admin['last_name'] 
                       else admin['username']
            }
            for admin in admins
        ]
        
        return JsonResponse({'admins': admin_list})
        
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


@login_required
def my_projects(request):
    """View for users to see their assigned projects and tasks"""
    user = request.user

    if user.role == 'collaborator':
        # Show projects where user is an active collaborator
        projects = Project.objects.filter(
            collaborations__collaborator=user,
            collaborations__is_active=True
        ).distinct().select_related('division', 'assigned_to_admin')
    else:
        # Show projects where user has assigned tasks
        projects = Project.objects.filter(
            tasks__assigned_to=user
        ).distinct().select_related('division', 'assigned_to_admin')

    # Add task statistics for each project
    project_stats = []
    for project in projects:
        user_tasks = project.tasks.filter(assigned_to=user)
        stats = {
            'project': project,
            'total_tasks': user_tasks.count(),
            'completed_tasks': user_tasks.filter(status='completed').count(),
            'pending_tasks': user_tasks.filter(status='pending').count(),
            'in_progress_tasks': user_tasks.filter(status='in_progress').count(),
            'overdue_tasks': user_tasks.filter(
                due_date__lt=timezone.now(),
                status__in=['pending', 'in_progress']
            ).count(),
        }
        stats['progress'] = (
            (stats['completed_tasks'] / stats['total_tasks'] * 100) 
            if stats['total_tasks'] > 0 else 0
        )
        project_stats.append(stats)

    context = {
        'project_stats': project_stats,
        'total_projects': len(project_stats),
    }
    return render(request, 'tasks/my_projects.html', context)


import os
import mimetypes
from django.http import Http404, FileResponse
from django.utils.encoding import smart_str

@login_required
def download_project_file(request, file_id):
    """Download project file with permission checking"""
    try:
        project_file = get_object_or_404(ProjectFile, id=file_id)
        user = request.user
        
        # Check permissions
        can_access = False
        if user.is_super_admin():
            can_access = True
        elif user.is_admin() and project_file.project.division == user.division:
            can_access = True
        elif project_file.project.tasks.filter(assigned_to=user).exists():
            can_access = True
        elif project_file.uploaded_by == user:
            can_access = True
            
        if not can_access:
            messages.error(request, "You don't have permission to access this file.")
            return redirect('project_detail', project_id=project_file.project.id)
        
        # Get the file path
        try:
            file_path = project_file.file.path
            if not os.path.exists(file_path):
                messages.error(request, "File not found on server.")
                return redirect('project_detail', project_id=project_file.project.id)
        except ValueError:
            # Handle case where file field is empty
            messages.error(request, "File path is invalid.")
            return redirect('project_detail', project_id=project_file.project.id)
        
        # Determine content type
        content_type, encoding = mimetypes.guess_type(file_path)
        if content_type is None:
            content_type = 'application/octet-stream'
        
        # Create response
        try:
            response = FileResponse(
                open(file_path, 'rb'),
                content_type=content_type,
                as_attachment=True,
                filename=smart_str(project_file.filename)
            )
            return response
        except IOError:
            messages.error(request, "Error reading file from server.")
            return redirect('project_detail', project_id=project_file.project.id)
            
    except ProjectFile.DoesNotExist:
        messages.error(request, "File not found.")
        return redirect('project_list')
    except Exception as e:
        messages.error(request, f"Error downloading file: {str(e)}")
        return redirect('project_list')


@login_required 
def view_project_file(request, file_id):
    """View project file inline (for images, PDFs, text files)"""
    try:
        project_file = get_object_or_404(ProjectFile, id=file_id)
        user = request.user
        
        # Check permissions (same as download)
        can_access = False
        if user.is_super_admin():
            can_access = True
        elif user.is_admin() and project_file.project.division == user.division:
            can_access = True
        elif project_file.project.tasks.filter(assigned_to=user).exists():
            can_access = True
        elif project_file.uploaded_by == user:
            can_access = True
            
        if not can_access:
            messages.error(request, "You don't have permission to access this file.")
            return redirect('project_detail', project_id=project_file.project.id)
        
        # Get the file path
        try:
            file_path = project_file.file.path
            if not os.path.exists(file_path):
                messages.error(request, "File not found on server.")
                return redirect('project_detail', project_id=project_file.project.id)
        except ValueError:
            messages.error(request, "File path is invalid.")
            return redirect('project_detail', project_id=project_file.project.id)
        
        # Determine content type
        content_type, encoding = mimetypes.guess_type(file_path)
        if content_type is None:
            content_type = 'application/octet-stream'
        
        # Create response for inline viewing
        try:
            response = FileResponse(
                open(file_path, 'rb'),
                content_type=content_type,
                as_attachment=False,  # View inline, not download
                filename=smart_str(project_file.filename)
            )
            return response
        except IOError:
            messages.error(request, "Error reading file from server.")
            return redirect('project_detail', project_id=project_file.project.id)
            
    except ProjectFile.DoesNotExist:
        messages.error(request, "File not found.")
        return redirect('project_list')
    except Exception as e:
        messages.error(request, f"Error viewing file: {str(e)}")
        return redirect('project_list')
    

@login_required
@require_POST
def add_comment_ajax(request, task_id):
    """AJAX view to add comment when status changes to in_progress"""
    try:
        task = get_object_or_404(Task, id=task_id)
        user = request.user
        
        # Check permissions - user must be assigned to task or be admin
        if not user.is_admin() and not task.is_assigned_to_user(user):
            return JsonResponse({'success': False, 'error': 'Permission denied'})
        
        # Parse request data
        data = json.loads(request.body)
        content = data.get('content', '').strip()
        
        if not content:
            return JsonResponse({'success': False, 'error': 'Comment content is required'})
        
        # Create the comment
        comment = Comment.objects.create(
            task=task,
            user=user,
            content=content,
            is_internal=False  # Status change comments are always public
        )
        
        # Create history entry
        TaskHistory.objects.create(
            task=task,
            user=user,
            action='Comment added (status change)',
            new_value=content[:100] + '...' if len(content) > 100 else content
        )
        
        return JsonResponse({
            'success': True, 
            'message': 'Comment added successfully',
            'comment_id': comment.id
        })
    
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})


# ----------------------------
# Main Activity Views
# ----------------------------

@login_required
def main_activity_list(request, project_id):
    """List all main activities for a project with collaborator support"""
    project = get_object_or_404(Project, id=project_id)
    user = request.user
    
    # Updated permission check to include collaborators
    can_view = (
        user.is_admin() or 
        project.tasks.filter(assigned_to=user).exists() or
        (user.role == 'collaborator' and project.collaborations.filter(
            collaborator=user, 
            is_active=True
        ).exists())
    )
    
    if not can_view:
        messages.error(request, "You don't have permission to view this project.")
        return redirect('project_list')
    
    main_activities = project.main_activities.all().order_by('-created_at')
    
    # Updated to allow collaborators to create activities
    can_create = (
        user.is_admin() or 
        (user.role == 'collaborator' and project.collaborations.filter(
            collaborator=user, 
            is_active=True
        ).exists())
    )
    
    context = {
        'project': project,
        'main_activities': main_activities,
        'can_create': can_create,
    }
    return render(request, 'tasks/main_activity_list.html', context)


@login_required
def main_activity_detail(request, project_id, main_activity_id):
    """View main activity details with creator-specific permissions"""
    try:
        project = get_object_or_404(Project, id=project_id)
        main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
        user = request.user

        # Check if user is collaborator
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )

        # Check if user is creator
        is_creator = main_activity.created_by == user

        # Show all sub-activities
        sub_activities = main_activity.sub_activities.all().order_by('-created_at')
        files = main_activity.files.all().order_by('-uploaded_at')

        # File upload handling - allow for everyone
        if request.method == "POST" and "upload_main_activity_file" in request.POST:
            file_form = MainActivityFileForm(request.POST, request.FILES)
            if file_form.is_valid() and request.FILES.get('file'):
                file_instance = file_form.save(commit=False)
                file_instance.main_activity = main_activity
                file_instance.uploaded_by = user
                file_instance.filename = file_instance.file.name
                file_instance.file_size = file_instance.file.size
                file_instance.file_type = file_instance.file.name.split('.')[-1].lower()
                file_instance.save()
                messages.success(request, "File uploaded successfully!")
                return redirect('main_activity_detail', project_id=project.id, main_activity_id=main_activity.id)
        else:
            file_form = MainActivityFileForm()

        context = {
            'project': project,
            'main_activity': main_activity,
            'sub_activities': sub_activities,
            'files': files,
            'file_form': file_form,
            'is_creator': is_creator,
            'is_admin': user.is_admin(),
            'is_collaborator': is_collaborator,
            'can_edit': is_creator or user.is_super_admin(),  # Only creator or super_admin can edit
            'can_delete': is_creator or user.is_super_admin(),  # Only creator or super_admin can delete
            'can_upload_files': True,  # Everyone can upload files
            'can_create_sub_activity': is_creator or user.is_super_admin()  # Only creator can create sub-activities
        }
        
        return render(request, 'tasks/main_activity_detail.html', context)

    except Exception as e:
        print(f"Debug - Error in main_activity_detail: {str(e)}")
        messages.error(request, f"Error loading main activity: {str(e)}")
        return redirect('project_detail', project_id=project_id)

@login_required
def main_activity_create(request, project_id):
    """Create main activity with enhanced collaboration support"""
    try:
        project = get_object_or_404(Project, id=project_id)
        user = request.user
        
        # Check if user is admin or active collaborator
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )
        
        # Permission check
        if not (user.is_admin() or is_collaborator):
            messages.error(request, "You don't have permission to create main activities.")
            return redirect('project_detail', project_id=project_id)

        if request.method == 'POST':
            form = MainActivityForm(request.POST, project=project, user=user)
            file_form = MainActivityFileForm(request.POST, request.FILES)
            
            if form.is_valid():
                main_activity = form.save(commit=False)
                main_activity.project = project
                main_activity.created_by = user
                main_activity.save()
                form.save_m2m()
                
                # Send email notifications to assigned team members
                assigned_users = main_activity.get_team_members()
                for assigned_user in assigned_users:
                    notify_user(
                        assigned_user,
                        subject=f"Main Activity Assignment: {main_activity.title}",
                        message=(
                            f"Dear {assigned_user.get_full_name() or assigned_user.username},\n\n"
                            f"{user.get_full_name() or user.username} has assigned you to a new main activity:\n\n"
                            f"Project: {project.title}\n"
                            f"Activity: {main_activity.title}\n"
                            f"Division: {project.division}\n"
                        
                            
                            "Your responsibilities include:\n"
                           
                            "• Coordinating with team members\n"
                            "• Tracking progress and deliverables\n"
                            "• Ensuring timely completion\n\n"
                            "Your contribution is essential for the success of this activity.\n"
                            "Please log in to the Task Manager to review the details and begin your work.\n\n"
                            "Best regards,\n"
                            f"{user.get_full_name() or user.username}\n"
                            f"{user.role.replace('_', ' ').title()}"
                        )
                    )
                # Handle file upload if provided
                if file_form.is_valid() and request.FILES.get('file'):
                    file_instance = file_form.save(commit=False)
                    file_instance.main_activity = main_activity
                    file_instance.uploaded_by = user
                    file_instance.filename = file_instance.file.name
                    file_instance.file_size = file_instance.file.size
                    file_instance.file_type = file_instance.file.name.split('.')[-1].lower()
                    file_instance.save()
                
                messages.success(request, f'Main activity "{main_activity.title}" created successfully.')
                return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity.id)
            else:
                for field, errors in form.errors.items():
                    for error in errors:
                        messages.error(request, f"{field}: {error}")
        else:
            form = MainActivityForm(project=project, user=user)
            file_form = MainActivityFileForm()
        
        context = {
            'project': project,
            'form': form,
            'file_form': file_form,
            'action': 'Create',
            'is_collaborator': is_collaborator
        }
        return render(request, 'tasks/main_activity_form.html', context)

    except Exception as e:
        print(f"Debug - Error in main_activity_create: {str(e)}")
        messages.error(request, f"Error creating main activity: {str(e)}")
        return redirect('project_detail', project_id=project_id)


@login_required
def main_activity_edit(request, project_id, main_activity_id):
    """Edit main activity with collaborator support"""
    project = get_object_or_404(Project, id=project_id)
    main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
    user = request.user
    # FIXED: Only allow creator or super_admin to edit
    if not (main_activity.created_by == user or user.is_super_admin()):
        messages.error(request, "Only the creator can edit this main activity.")
        return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity_id)
    
    # Updated permission check for collaborators
    is_collaborator = (
        user.role == 'collaborator' and 
        project.collaborations.filter(
            collaborator=user, 
            is_active=True
        ).exists()
    )
    
    if not (user.is_admin() or is_collaborator):
        messages.error(request, "You don't have permission to edit main activities.")
        return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity_id)
    
    if request.method == 'POST':
        form = MainActivityForm(request.POST, instance=main_activity, project=project, user=user)
        file_form = MainActivityFileForm(request.POST, request.FILES)
        
        if form.is_valid():
            main_activity = form.save(commit=False)
            main_activity.save()
            form.save_m2m()

            if file_form.is_valid() and request.FILES.get('file'):
                file_instance = file_form.save(commit=False)
                file_instance.main_activity = main_activity
                file_instance.uploaded_by = user
                file_instance.filename = file_instance.file.name
                file_instance.file_size = file_instance.file.size
                file_instance.file_type = file_instance.file.name.split('.')[-1].lower()
                file_instance.save()
            
            messages.success(request, f'Main activity "{main_activity.title}" updated successfully.')
            return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity.id)
    else:
        form = MainActivityForm(instance=main_activity, project=project, user=user)
        file_form = MainActivityFileForm()
    
    context = {
        'project': project,
        'main_activity': main_activity,
        'form': form,
        'file_form': file_form,
        'action': 'Edit',
        'is_collaborator': is_collaborator,
    }
    return render(request, 'tasks/main_activity_form.html', context)


@login_required
def main_activity_delete(request, project_id, main_activity_id):
    """Delete a main activity"""
    project = get_object_or_404(Project, id=project_id)
    main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
    
    # Check permissions
    if not request.user.is_admin():
        messages.error(request, "You don't have permission to delete main activities.")
        return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity_id)
    
    if request.method == 'POST':
        title = main_activity.title
        main_activity.delete()
        messages.success(request, f'Main activity "{title}" deleted successfully.')
        return redirect('project_detail', project_id=project_id)
    
    context = {
        'project': project,
        'main_activity': main_activity,
    }
    return render(request, 'tasks/main_activity_confirm_delete.html', context)

@login_required
def main_activity_file_upload(request, main_activity_id):
    main_activity = get_object_or_404(MainActivity, id=main_activity_id)
    if request.method == 'POST' and request.user.has_perm('can_edit', main_activity):
        uploaded_file = request.FILES.get('file')
        if uploaded_file:
            MainActivityFile.objects.create(
                main_activity=main_activity,
                file=uploaded_file,
                filename=uploaded_file.name,
                uploaded_by=request.user,
                file_size=uploaded_file.size,
                file_type=uploaded_file.name.split('.')[-1].lower()
            )
        return redirect('main_activity_detail', project_id=main_activity.project.id, main_activity_id=main_activity.id)
    return redirect('main_activity_detail', project_id=main_activity.project.id, main_activity_id=main_activity.id)

# ----------------------------
# Sub Activity Views
# ----------------------------

@login_required
def sub_activity_list(request, project_id, main_activity_id):
    """List all sub-activities for a main activity"""
    project = get_object_or_404(Project, id=project_id)
    main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
    
    # Check permissions
    if not request.user.is_admin() and not main_activity.get_team_members().filter(id=request.user.id).exists():
        messages.error(request, "You don't have permission to view this main activity.")
        return redirect('project_detail', project_id=project_id)
    
    sub_activities = main_activity.sub_activities.all().order_by('-created_at')
    
    context = {
        'project': project,
        'main_activity': main_activity,
        'sub_activities': sub_activities,
        'can_create': request.user.is_admin(),
    }
    return render(request, 'tasks/sub_activity_list.html', context)





@login_required
def sub_activity_create(request, project_id, main_activity_id):
    """Create sub-activity with enhanced collaboration support"""
    try:
        project = get_object_or_404(Project, id=project_id)
        main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
        user = request.user

        # Check if user is admin or active collaborator
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )
        # Check if user is creator of main activity
        is_creator = main_activity.created_by == user
        # Permission check
        if not (is_creator or user.is_super_admin()):
            messages.error(request, "Only the creator of the main activity can add sub-activities.")
            return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity_id)

        if request.method == 'POST':
            form = SubActivityForm(request.POST, main_activity=main_activity, user=user)
            file_form = SubActivityFileForm(request.POST, request.FILES)

            if form.is_valid():
                sub_activity = form.save(commit=False)
                sub_activity.main_activity = main_activity
                sub_activity.created_by = user
                sub_activity.save()
                form.save_m2m()
                
                # Send email notifications to assigned team members
                assigned_users = sub_activity.get_team_members()
                for assigned_user in assigned_users:
                    notify_user(
                        assigned_user,
                        subject=f"Sub-Activity Assignment: {sub_activity.title}",
                        message=(
                            f"Dear {assigned_user.get_full_name() or assigned_user.username},\n\n"
                            f"{user.get_full_name() or user.username} has assigned you to a sub-activity in:\n\n"
                            f"Project: {project.title}\n"
                            f"Main Activity: {main_activity.title}\n"
                            f"Sub-Activity: {sub_activity.title}\n"
                            f"Division: {project.division}\n"
                            
                            
                            "Your responsibilities include:\n"
                            "• Working on assigned tasks\n"
                            "• Collaborating with team members\n"
                            "• Updating progress regularly\n"
                            "• Meeting activity deadlines\n\n"
                            "Your contribution is vital for completing this activity successfully.\n"
                            "Please log in to the Task Manager to review the details and begin your work.\n\n"
                            "Best regards,\n"
                            f"{user.get_full_name() or user.username}\n"
                            f"{user.role.replace('_', ' ').title()}"
                        )
                    )

                # Handle file upload
                if file_form.is_valid() and request.FILES.get('file'):
                    file_instance = file_form.save(commit=False)
                    file_instance.sub_activity = sub_activity
                    file_instance.uploaded_by = user
                    file_instance.filename = file_instance.file.name
                    file_instance.file_size = file_instance.file.size
                    file_instance.file_type = file_instance.file.name.split('.')[-1].lower()
                    file_instance.save()

                messages.success(request, f'Sub-activity "{sub_activity.title}" created successfully.')
                return redirect('sub_activity_detail', 
                              project_id=project_id, 
                              main_activity_id=main_activity_id, 
                              sub_activity_id=sub_activity.id)
        else:
            form = SubActivityForm(main_activity=main_activity, user=user)
            file_form = SubActivityFileForm()

        context = {
            'project': project,
            'main_activity': main_activity,
            'form': form,
            'file_form': file_form,
            'action': 'Create',
            'is_collaborator': is_collaborator
        }
        return render(request, 'tasks/sub_activity_form.html', context)

    except Exception as e:
        print(f"Debug - Error in sub_activity_create: {str(e)}")
        messages.error(request, f"Error creating sub-activity: {str(e)}")
        return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity_id)

#sub_activity_detail view with collaboration support
@login_required
def sub_activity_detail(request, project_id, main_activity_id, sub_activity_id):
    """View sub-activity details with creator-specific permissions"""
    try:
        project = get_object_or_404(Project, id=project_id)
        main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
        sub_activity = get_object_or_404(SubActivity, id=sub_activity_id, main_activity=main_activity)
        user = request.user

        # Check if user is collaborator
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )

        # Check if user is creator
        is_creator = sub_activity.created_by == user

        # Show all tasks
        tasks = sub_activity.tasks.all().order_by('-created_at')
        files = sub_activity.files.all().order_by('-uploaded_at')

        context = {
            'project': project,
            'main_activity': main_activity,
            'sub_activity': sub_activity,
            'tasks': tasks,
            'files': files,
            'file_form': SubActivityFileForm(),
            'is_creator': is_creator,
            'is_admin': user.is_admin(),
            'is_collaborator': is_collaborator,
            'can_edit': is_creator or user.is_super_admin(),  # Only creator or super_admin can edit
            'can_delete': is_creator or user.is_super_admin(),  # Only creator or super_admin can delete
            'can_upload_files': True,  # Everyone can upload files
            'can_create_task': sub_activity.created_by == user or user.is_super_admin()  
        }
        return render(request, 'tasks/sub_activity_detail.html', context)

    except Exception as e:
        print(f"Debug - Error in sub_activity_detail: {str(e)}")
        messages.error(request, f"Error loading sub-activity: {str(e)}")
        return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity_id)


@login_required
def sub_activity_edit(request, project_id, main_activity_id, sub_activity_id):
    """Edit sub-activity with collaboration support"""
    try:
        project = get_object_or_404(Project, id=project_id)
        main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
        sub_activity = get_object_or_404(SubActivity, id=sub_activity_id, main_activity=main_activity)
        user = request.user
        
        # FIXED: Only allow creator or super_admin to edit
        if not (sub_activity.created_by == user or user.is_super_admin()):
            messages.error(request, "Only the creator can edit this sub-activity.")
            return redirect('sub_activity_detail', 
                          project_id=project_id, 
                          main_activity_id=main_activity_id, 
                          sub_activity_id=sub_activity_id)

        # Check if user is admin or active collaborator
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )

        # Permission check - allow both admins and collaborators who created the sub-activity
        if not (user.is_admin() or (is_collaborator and sub_activity.created_by == user)):
            messages.error(request, "You don't have permission to edit this sub-activity.")
            return redirect('sub_activity_detail', 
                          project_id=project_id, 
                          main_activity_id=main_activity_id, 
                          sub_activity_id=sub_activity_id)

        if request.method == 'POST':
            form = SubActivityForm(request.POST, instance=sub_activity, main_activity=main_activity, user=user)
            file_form = SubActivityFileForm(request.POST, request.FILES)

            if form.is_valid():
                sub_activity = form.save(commit=False)
                sub_activity.save()
                form.save_m2m()

                # Handle file upload
                if file_form.is_valid() and request.FILES.get('file'):
                    file_instance = file_form.save(commit=False)
                    file_instance.sub_activity = sub_activity
                    file_instance.uploaded_by = user
                    file_instance.filename = file_instance.file.name
                    file_instance.file_size = file_instance.file.size
                    file_instance.file_type = file_instance.file.name.split('.')[-1].lower()
                    file_instance.save()

                messages.success(request, f'Sub-activity "{sub_activity.title}" updated successfully.')
                return redirect('sub_activity_detail', 
                              project_id=project_id, 
                              main_activity_id=main_activity_id, 
                              sub_activity_id=sub_activity.id)
        else:
            form = SubActivityForm(instance=sub_activity, main_activity=main_activity, user=user)
            file_form = SubActivityFileForm()

        context = {
            'project': project,
            'main_activity': main_activity,
            'sub_activity': sub_activity,
            'form': form,
            'file_form': file_form,
            'action': 'Edit',
            'is_collaborator': is_collaborator
        }
        return render(request, 'tasks/sub_activity_form.html', context)

    except Exception as e:
        print(f"Debug - Error in sub_activity_edit: {str(e)}")
        messages.error(request, f"Error editing sub-activity: {str(e)}")
        return redirect('sub_activity_detail', 
                      project_id=project_id, 
                      main_activity_id=main_activity_id, 
                      sub_activity_id=sub_activity_id)


@login_required
def sub_activity_delete(request, project_id, main_activity_id, sub_activity_id):
    """Delete sub-activity with collaboration support"""
    try:
        project = get_object_or_404(Project, id=project_id)
        main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
        sub_activity = get_object_or_404(SubActivity, id=sub_activity_id, main_activity=main_activity)
        user = request.user

        # Check if user is admin or active collaborator who created the sub-activity
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )

        if not (user.is_admin() or (is_collaborator and sub_activity.created_by == user)):
            messages.error(request, "You don't have permission to delete this sub-activity.")
            return redirect('sub_activity_detail', 
                          project_id=project_id, 
                          main_activity_id=main_activity_id, 
                          sub_activity_id=sub_activity_id)

        if request.method == 'POST':
            title = sub_activity.title
            sub_activity.delete()
            messages.success(request, f'Sub-activity "{title}" deleted successfully.')
            return redirect('main_activity_detail', project_id=project_id, main_activity_id=main_activity_id)

        context = {
            'project': project,
            'main_activity': main_activity,
            'sub_activity': sub_activity,
            'is_collaborator': is_collaborator
        }
        return render(request, 'tasks/sub_activity_confirm_delete.html', context)

    except Exception as e:
        print(f"Debug - Error in sub_activity_delete: {str(e)}")
        messages.error(request, f"Error deleting sub-activity: {str(e)}")
        return redirect('sub_activity_detail', 
                      project_id=project_id, 
                      main_activity_id=main_activity_id, 
                      sub_activity_id=sub_activity_id)


# ----------------------------
# Task Creation within Sub-Activities
# ----------------------------

@login_required
def sub_activity_task_create(request, project_id, main_activity_id, sub_activity_id):
    """Create a task within a sub-activity with collaborator support"""
    try:
        project = get_object_or_404(Project, id=project_id)
        main_activity = get_object_or_404(MainActivity, id=main_activity_id, project=project)
        sub_activity = get_object_or_404(SubActivity, id=sub_activity_id, main_activity=main_activity)
        user = request.user

        # Check if user is admin or active collaborator
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )
        # Check if user is creator of main activity
        is_creator = sub_activity.created_by == user
        # Permission check for both admin and collaborator
        if not (is_creator or user.is_super_admin()):
            messages.error(request, "Only the creator of the main activity can add tasks to sub-activities.")
            return redirect('sub_activity_detail', 
                          project_id=project_id, 
                          main_activity_id=main_activity_id,
                          sub_activity_id=sub_activity_id)
        
        if request.method == 'POST':
            form = TaskForm(request.POST, request.FILES, user=user, project=project)
            
            if form.is_valid():
                task = form.save(commit=False)
                task.sub_activity = sub_activity
                task.project = project
                task.division = project.division
                task.created_by = user
                task.save()

                # Handle file attachments
                for f in request.FILES.getlist('files'):
                    TaskAttachment.objects.create(
                        task=task,
                        file=f,
                        filename=f.name,
                        uploaded_by=user,
                        file_size=f.size,
                        file_type=f.name.split('.')[-1].lower()
                    )
                
                # Save many-to-many relationships
                form.save_m2m()

                # Notify assigned users
                for assignee in task.assigned_to.all():
                    notify_user(
                        assignee,
                        subject=f"Task Assignment: {task.title}",
                        message=(
                            f"Dear {assignee.get_full_name() or assignee.username},\n\n"
                            f"{user.get_full_name() or user.username} has assigned you to:\n\n"
                            f"Task: {task.title}\n"
                            f"Project: {project.title}\n"
                            # f"Sub-Activity: {sub_activity.title}\n"
                            # f"Main Activity: {main_activity.title}\n"
                            f"Division: {project.division}\n\n"
                            
                            "Your role is crucial for the successful completion of this task.\n"
                            "The team counts on your expertise and commitment.\n\n"
                            "Please log in to the Task Manager to review the task details and begin your work.\n\n"
                            "Best regards,\n"
                            f"{user.get_full_name() or user.username}\n"
                            
                        )
                    )
                
                messages.success(request, f'Task "{task.title}" created successfully.')
                return redirect('task_detail', task_id=task.id)
            else:
                for field, errors in form.errors.items():
                    for error in errors:
                        messages.error(request, f"{field}: {error}")
        else:
            form = TaskForm(user=user, project=project)
        
        context = {
            'project': project,
            'main_activity': main_activity,
            'sub_activity': sub_activity,
            'form': form,
            'action': 'Create',
            'is_collaborator': is_collaborator,
            'can_assign_tasks': user.is_admin() or is_collaborator
        }
        return render(request, 'tasks/task_form.html', context)

    except Exception as e:
        print(f"Debug - Error in sub_activity_task_create: {str(e)}")
        messages.error(request, f"Error creating task: {str(e)}")
        return redirect('sub_activity_detail', 
                      project_id=project_id, 
                      main_activity_id=main_activity_id, 
                      sub_activity_id=sub_activity_id)


# ----------------------------
# File Management Views
# ----------------------------

@login_required
def main_activity_file_delete(request, file_id):
    """Delete a main activity file with collaborator support"""
    try:
        file_obj = get_object_or_404(MainActivityFile, id=file_id)
        project = file_obj.main_activity.project
        user = request.user

        # Check if user is admin or active collaborator
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )
        
        # Allow deletion if user is admin, file uploader, or collaborator who created the main activity
        can_delete = (
            user.is_admin() or 
            file_obj.uploaded_by == user or
            (is_collaborator and file_obj.main_activity.created_by == user)
        )

        if not can_delete:
            messages.error(request, "You don't have permission to delete this file.")
            return redirect('main_activity_detail', 
                          project_id=project.id, 
                          main_activity_id=file_obj.main_activity.id)
        
        if request.method == 'POST':
            main_activity = file_obj.main_activity
            filename = file_obj.filename
            file_obj.delete()
            messages.success(request, f'File "{filename}" deleted successfully.')
            return redirect('main_activity_detail', 
                          project_id=project.id, 
                          main_activity_id=main_activity.id)
        
        context = {
            'file': file_obj,
            'main_activity': file_obj.main_activity,
            'project': project,
            'is_collaborator': is_collaborator
        }
        return render(request, 'tasks/main_activity_file_confirm_delete.html', context)

    except Exception as e:
        print(f"Debug - Error in main_activity_file_delete: {str(e)}")
        messages.error(request, f"Error deleting file: {str(e)}")
        return redirect('project_list')


@login_required
def sub_activity_file_delete(request, file_id):
    """Delete a sub-activity file with collaborator support"""
    try:
        file_obj = get_object_or_404(SubActivityFile, id=file_id)
        project = file_obj.sub_activity.main_activity.project
        user = request.user

        # Check if user is admin or active collaborator
        is_collaborator = (
            user.role == 'collaborator' and 
            project.collaborations.filter(
                collaborator=user, 
                is_active=True
            ).exists()
        )
        
        # Allow deletion if user is admin, file uploader, or collaborator who created the sub-activity
        can_delete = (
            user.is_admin() or 
            file_obj.uploaded_by == user or
            (is_collaborator and file_obj.sub_activity.created_by == user)
        )

        if not can_delete:
            messages.error(request, "You don't have permission to delete this file.")
            return redirect('sub_activity_detail', 
                          project_id=project.id, 
                          main_activity_id=file_obj.sub_activity.main_activity.id,
                          sub_activity_id=file_obj.sub_activity.id)
        
        if request.method == 'POST':
            sub_activity = file_obj.sub_activity
            filename = file_obj.filename
            file_obj.delete()
            messages.success(request, f'File "{filename}" deleted successfully.')
            return redirect('sub_activity_detail', 
                          project_id=project.id, 
                          main_activity_id=sub_activity.main_activity.id,
                          sub_activity_id=sub_activity.id)
        
        context = {
            'file': file_obj,
            'sub_activity': file_obj.sub_activity,
            'main_activity': file_obj.sub_activity.main_activity,
            'project': project,
            'is_collaborator': is_collaborator,
            'can_delete': can_delete  # Added for template
        }
        
        # Ensure template exists in correct location
        return render(request, 'tasks/sub_activity_file_confirm_delete.html', context)

    except Exception as e:
        print(f"Debug - Error in sub_activity_file_delete: {str(e)}")
        messages.error(request, f"Error deleting file: {str(e)}")
        return redirect('project_list')


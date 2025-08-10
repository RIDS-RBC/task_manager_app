from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth import authenticate
from django.db.models import Q, Case, When, IntegerField
from django.contrib.auth import get_user_model
from .models import (
    User, Task, Comment, Division, Project, ProjectFile, 
    MainActivity, ProjectCollaboration,SubActivity, MainActivityFile, SubActivityFile, TaskAttachment
)
from tinymce.widgets import TinyMCE


class CustomUserCreationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=30, required=True)
    last_name = forms.CharField(max_length=30, required=True)
    organization = forms.CharField(
        max_length=255, 
        required=False,  # Make it optional
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Your Organization (Optional)'
        }),
        help_text="Enter your organization name if applicable"
    )
    division = forms.ModelChoiceField(
        queryset=Division.objects.all(), 
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'}),
        help_text="Select your division. Leave empty if you're registering as an external collaborator."
    )
    phone = forms.CharField(max_length=20, required=False)
    
    class Meta:
        model = User
        fields = (
            'username', 'email', 'first_name', 'last_name', 
            'organization', 'division', 'phone', 'password1', 'password2'
        )
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Add Bootstrap classes
        for field_name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-control'
            if field_name in ['password1', 'password2']:
                field.widget.attrs['placeholder'] = field.label

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data['last_name']
        user.organization = self.cleaned_data.get('organization', '')  # Handle optional organization
        user.is_active = False  # Inactive until approved
        user.role = 'user'     # Default role
        
        if commit:
            user.save()
        return user

class CustomAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            field.widget.attrs['class'] = 'form-control'
            field.widget.attrs['placeholder'] = field.label


class TaskForm(forms.ModelForm):
    due_date = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local', 'class': 'form-control'}),
        required=False
    )
    
    assigned_to = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'form-check-input'}),
        required=True,
        help_text="Select one or more users to assign this task to"
    )

    files = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={
            'class': 'form-control',
            'accept': '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv,.png,.jpg,.jpeg,.gif,.zip,.rar'
        }),
        help_text="Upload task files (PDF, Word, Excel, images, etc.)"
    )

    class Meta:
        model = Task
        fields = ['title', 'description', 'status', 'due_date', 'priority', 'assigned_to', 'estimated_hours']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Task title'}),
            'description': TinyMCE(attrs={'cols': 80, 'rows': 30}),
            'priority': forms.Select(attrs={'class': 'form-control'}),
            'status': forms.Select(attrs={'class': 'form-control'}),
            'estimated_hours': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5', 'min': '0'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        project = kwargs.pop('project', None)
        super().__init__(*args, **kwargs)

        self._project = project
        self._user = user

        # Handle status field for new vs existing tasks
        if not self.instance.pk:
            self.fields['status'].widget = forms.HiddenInput()
            self.fields['status'].initial = 'pending'
            self.fields['status'].required = False
        else:
            self.fields['status'].widget.attrs.update({'class': 'form-control'})
            self.fields['status'].required = True

        # Handle project field
        if project:
            self.fields['project'] = forms.ModelChoiceField(
                queryset=Project.objects.filter(id=project.id),
                initial=project,
                widget=forms.HiddenInput(),
                required=True
            )

        # Set up user filtering logic based on role
        if user:
            try:
                if user.role in ['collaborator', 'collab_user']:
                    # Collaborators can assign to collab_users and themselves
                    self.fields['assigned_to'].queryset = User.objects.filter(
                        Q(role='collab_user', is_active=True) |
                        Q(id=user.id)
                    ).distinct()
                    self.fields['assigned_to'].help_text = "Select collaborator team members"
                elif user.is_super_admin():
                    self.fields['assigned_to'].queryset = User.objects.filter(
                        is_active=True
                    ).order_by('first_name', 'last_name')
                elif user.is_admin():
                    if project and project.division:
                        self.fields['assigned_to'].queryset = User.objects.filter(
                            division=project.division,
                            is_active=True
                        ).order_by('first_name', 'last_name')
                    else:
                        self.fields['assigned_to'].queryset = User.objects.filter(
                            division=user.division,
                            is_active=True
                        ).order_by('first_name', 'last_name')
                else:
                    self.fields['assigned_to'].queryset = User.objects.filter(id=user.id)
                    self.fields['assigned_to'].initial = [user]
            except Exception as e:
                print(f"TaskForm user filtering error: {e}")
                self.fields['assigned_to'].queryset = User.objects.none()

    def clean(self):
        cleaned_data = super().clean()
        title = cleaned_data.get('title')
        assigned_to = cleaned_data.get('assigned_to')
        project = cleaned_data.get('project')
            
        if title and len(title.strip()) < 3:
            raise forms.ValidationError("Task title must be at least 3 characters long.")
        
        if not assigned_to:
            raise forms.ValidationError("Please select at least one user to assign this task to.")
        
        # Handle division assignment
        if project:
            self.instance.division = project.division
        elif self._user and self._user.role not in ['collaborator', 'collab_user']:
            if self._user.division:
                self.instance.division = self._user.division
            else:
                raise forms.ValidationError("Division is required for non-collaborator users.")
        
        if not self.instance.pk:
            cleaned_data['status'] = 'pending'
                
        return cleaned_data
    
    
#class to upload another file to task
class TaskAttachmentForm(forms.ModelForm):
    file = forms.FileField(
        required=True,
        widget=forms.FileInput(attrs={
            'class': 'form-control',
            'accept': '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv,.png,.jpg,.jpeg,.zip'
        })
    )

    class Meta:
        model = TaskAttachment
        fields = ['file']
        widgets = {
            'file': forms.ClearableFileInput(attrs={'class': 'form-control'})
        }

    def clean_file(self):
        file = self.cleaned_data.get('file')
        if file:
            allowed_extensions = [
                'pdf', 'doc', 'docx', 'xls', 'xlsx',
                'ppt', 'pptx', 'txt', 'csv', 'png',
                'jpg', 'jpeg', 'zip'
            ]
            ext = file.name.split('.')[-1].lower()
            if ext not in allowed_extensions:
                raise forms.ValidationError(
                    f"Invalid file type. Allowed types: {', '.join(allowed_extensions)}"
                )
        return file
                      
class TaskUpdateForm(forms.ModelForm):
    actual_hours = forms.DecimalField(
        max_digits=5, decimal_places=2, required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5'})
    )
    
    class Meta:
        model = Task
        fields = ['status', 'actual_hours']
        widgets = {
            'status': forms.Select(attrs={'class': 'form-control'}),
        }


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ['content', 'is_internal']
        widgets = {
            'content': forms.Textarea(attrs={
                'class': 'form-control', 
                'rows': 3, 
                'placeholder': 'Add your comment...'
            }),
            'is_internal': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
    
    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        
        # Only admins can create internal comments
        if user and not user.is_admin():
            self.fields.pop('is_internal')


class TaskFilterForm(forms.Form):
    STATUS_CHOICES = [('', 'All Statuses')] + Task.STATUS_CHOICES
    PRIORITY_CHOICES = [('', 'All Priorities')] + Task.PRIORITY_CHOICES
    
    status = forms.ChoiceField(
        choices=STATUS_CHOICES, 
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )
    priority = forms.ChoiceField(
        choices=PRIORITY_CHOICES, 
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'})
    )
    assigned_to = forms.ModelChoiceField(
        queryset=User.objects.all(),
        required=False,
        empty_label="All Users",
        widget=forms.Select(attrs={'class': 'form-control'})
    )
    date_from = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
    )
    date_to = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'})
    )
    
    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        
        if user and user.division:
            # Filter users by division for non-super admins
            if not user.is_super_admin():
                self.fields['assigned_to'].queryset = User.objects.filter(
                    division=user.division
                ).select_related('division')  # Add select_related for better performance


class UserManagementForm(forms.ModelForm):
    """Form for managing users and assigning roles"""
    role = forms.ChoiceField(
        choices=[
            ('user', 'User'),
            ('admin', 'Admin'),
            ('super_admin', 'Super Admin'),
            ('collaborator', 'Project Collaborator'),
            ('collab_user', 'Collaborator Team Member')
        ],
        required=True,
        widget=forms.Select(attrs={
            'class': 'form-control',
            'id': 'role-select'
        })
    )

    division = forms.ModelChoiceField(
        queryset=Division.objects.all(),
        required=False,
        widget=forms.Select(attrs={
            'class': 'form-control',
            'id': 'division-select'
        })
    )

    class Meta:
        model = User
        fields = [
            'username', 'email', 'first_name', 'last_name',
            'division', 'role', 'is_active', 'phone'
        ]
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'})
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)

        # Set initial role value from instance
        if self.instance and self.instance.pk:
            self.initial['role'] = self.instance.role
            
        # Restrict role choices based on acting user's permissions
        if user and not user.is_super_admin():
            self.fields['role'].choices = [
                choice for choice in self.fields['role'].choices 
                if choice[0] not in ['admin', 'super_admin']
            ]
            # Regular admins can only see their division
            if user.division:
                self.fields['division'].queryset = Division.objects.filter(id=user.division.id)

        # Add help texts
        self.fields['division'].help_text = "Required for internal users, leave empty for collaborators"
        self.fields['role'].help_text = "Assign user role (affects permissions and access)"
        self.fields['is_active'].help_text = "Enable/disable user access"

    def clean(self):
        cleaned_data = super().clean()
        role = cleaned_data.get('role')
        division = cleaned_data.get('division')
        is_active = cleaned_data.get('is_active')

        if not role:
            raise forms.ValidationError('Role is required')

        # Division validation based on role
        if role in ['collaborator', 'collab_user']:
            if division:
                raise forms.ValidationError({
                    'division': 'External collaborators should not be assigned to a division'
                })
        elif role == 'user':
            if not division:
                raise forms.ValidationError({
                    'division': 'Internal users must be assigned to a division'
                })
        
        # Admin status validations
        if role in ['admin', 'super_admin']:
            if not is_active:
                raise forms.ValidationError('Admin users must be active')
            if not division and role == 'admin':
                raise forms.ValidationError('Admin users must be assigned to a division')

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        
        # Explicitly set the role
        user.role = self.cleaned_data['role']
        
        # Handle division based on role
        if user.role in ['collaborator', 'collab_user']:
            user.division = None
        
        # Ensure admin users are active
        if user.role in ['admin', 'super_admin']:
            user.is_active = True
            
        if commit:
            user.save()
            self.save_m2m()
        
        return user

class DivisionForm(forms.ModelForm):
    class Meta:
        model = Division
        fields = ['name', 'description']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Division Name'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Description (optional)'}),
        }


User = get_user_model()

class ProjectForm(forms.ModelForm):
    collaborator = forms.ModelChoiceField(
        queryset=User.objects.filter(role='collaborator', is_active=True),
        required=False,
        widget=forms.Select(attrs={'class': 'form-control'}),
        help_text="External collaborator who will manage this project"
    )

    class Meta:
        model = Project
        fields = ['title', 'description', 'division', 'assigned_to_admin', 'collaborator']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Project Title'}),
            'description': TinyMCE(attrs={'cols': 80, 'rows': 30}),
            'division': forms.Select(attrs={'class': 'form-control', 'id': 'id_division'}),
            'assigned_to_admin': forms.Select(attrs={'class': 'form-control', 'id': 'id_assigned_to_admin'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        self._user = user

        # Filter collaborator choices
        self.fields['collaborator'].queryset = User.objects.filter(
            role='collaborator',
            is_active=True
        )

        # Add form-control class to all fields except TinyMCE
        for field_name, field in self.fields.items():
            if field_name != 'description' and 'class' not in field.widget.attrs:
                field.widget.attrs['class'] = 'form-control'
        
        try:
            if user and user.is_super_admin():
                # Super admin can select any division and any admin
                self.fields['division'].queryset = Division.objects.all()
                self.fields['assigned_to_admin'].queryset = User.objects.filter(
                    role__in=['admin', 'super_admin'],
                    is_active=True
                ).select_related('division')
                
                self.fields['assigned_to_admin'].empty_label = "Select Admin (choose division first)"
                
            elif user and user.is_admin():
                # Regular admin can only assign to their division
                if user.division:
                    self.fields['division'].queryset = Division.objects.filter(id=user.division.id)
                    self.fields['division'].initial = user.division
                    self.fields['assigned_to_admin'].queryset = User.objects.filter(
                        division=user.division,
                        role__in=['admin', 'super_admin'],
                        is_active=True
                    )
                else:
                    self.fields['division'].queryset = Division.objects.all()
                    self.fields['assigned_to_admin'].queryset = User.objects.filter(
                        role__in=['admin', 'super_admin'],
                        is_active=True
                    )
            else:
                # Non-admin users should not access this form
                self.fields['division'].queryset = Division.objects.none()
                self.fields['assigned_to_admin'].queryset = User.objects.none()
                
        except Exception as e:
            print(f"Error in ProjectForm initialization: {str(e)}")
            # Fallback querysets
            self.fields['division'].queryset = Division.objects.all()
            self.fields['assigned_to_admin'].queryset = User.objects.filter(
                role__in=['admin', 'super_admin'],
                is_active=True
            )

    def clean(self):
        cleaned_data = super().clean()
        division = cleaned_data.get('division')
        assigned_to_admin = cleaned_data.get('assigned_to_admin')
        
        # Validate that the selected admin belongs to the selected division
        if division and assigned_to_admin:
            if assigned_to_admin.division != division:
                raise forms.ValidationError(
                    f"Selected admin ({assigned_to_admin.get_display_name()}) "
                    f"does not belong to division '{division.name}'. "
                    f"Please select an admin from the chosen division."
                )
        
        return cleaned_data

    def save(self, commit=True):
        project = super().save(commit=False)
        if not project.pk:  # New project
            project.status = 'planning'
            project.created_by = self._user
        if commit:
            project.save()
            # Add collaborator if selected
            collaborator = self.cleaned_data.get('collaborator')
            if collaborator:
                ProjectCollaboration.objects.create(
                    project=project,
                    collaborator=collaborator,
                    created_by=self._user
                )
        return project

#upload form for project files      
class ProjectFileForm(forms.ModelForm):
    file = forms.FileField(
        required=True,
        widget=forms.FileInput(attrs={
            'class': 'form-control',
            'accept': '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv,.png,.jpg,.jpeg,.zip'
        }),
        help_text="Upload project files (PDF, Word, Excel, PowerPoint, images, etc.)"
    )
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 2,
            'placeholder': 'Optional description for this file'
        })
    )

    class Meta:
        model = ProjectFile
        fields = ['file', 'description']

    def clean_file(self):
        file = self.cleaned_data.get('file')
        if file:
            # Check file size (10 MB limit)
            #if file.size > 10 * 1024 * 1024:
            #    raise forms.ValidationError("File size must be under 10MB")
            
            # Check file extension
            allowed_extensions = [
                'pdf', 'doc', 'docx', 'xls', 'xlsx',
                'ppt', 'pptx', 'txt', 'csv', 'png',
                'jpg', 'jpeg', 'zip'
            ]
            ext = file.name.split('.')[-1].lower()
            if ext not in allowed_extensions:
                raise forms.ValidationError(
                    f"Invalid file type. Allowed types: {', '.join(allowed_extensions)}"
                )
        return file

# ----------------------------
# Forms for MainActivity and SubActivity
# ----------------------------

class MainActivityForm(forms.ModelForm):
    start_date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        required=False
    )
    end_date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        required=False
    )
    assignees = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'form-check-input'}),
        label="Assignees"
    )

    class Meta:
        model = MainActivity
        fields = ['title', 'description', 'status', 'priority', 'assignees', 'start_date', 'end_date']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': TinyMCE(attrs={'class': 'form-control', 'rows': 4}),
            'status': forms.Select(attrs={'class': 'form-control'}),
            'priority': forms.Select(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        project = kwargs.pop('project', None)
        user = kwargs.pop('user', None)
        instance = kwargs.get('instance', None)  # Add this line to get instance
        super().__init__(*args, **kwargs)

        if project and user:
            # First set up assignee queryset as before
            if user.is_collaborator():
                self.fields['assignees'].queryset = User.objects.filter(
                    role='collab_user',
                    is_active=True
                )
                self.fields['assignees'].help_text = "Select collaborator team members"
            else:
                self.fields['assignees'].queryset = User.objects.filter(
                    division=project.division,
                    is_active=True
                )
                self.fields['assignees'].help_text = "Select users from division"

            # Now handle edit permissions
            if instance and not (user.is_super_admin() or instance.created_by == user):
                # Make all fields readonly for non-creators
                for field_name, field in self.fields.items():
                    if isinstance(field.widget, forms.Select):
                        field.widget.attrs['disabled'] = True
                    elif isinstance(field.widget, forms.CheckboxSelectMultiple):
                        field.widget.attrs['disabled'] = True
                    else:
                        field.widget.attrs['readonly'] = True

class SubActivityForm(forms.ModelForm):
    start_date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        required=False
    )
    end_date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
        required=False
    )
    assignees = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'form-check-input'}),
        label="Assignees"
    )

    class Meta:
        model = SubActivity
        fields = ['title', 'description', 'status', 'priority', 'assignees', 'start_date', 'end_date']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': TinyMCE(attrs={'class': 'form-control', 'rows': 4}),
            'status': forms.Select(attrs={'class': 'form-control'}),
            'priority': forms.Select(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        main_activity = kwargs.pop('main_activity', None)
        user = kwargs.pop('user', None)
        instance = kwargs.get('instance', None)  # Add this line to get instance
        super().__init__(*args, **kwargs)

        if main_activity and user:
            # First set up assignee queryset as before
            if user.is_collaborator():
                self.fields['assignees'].queryset = User.objects.filter(
                    role='collab_user',
                    is_active=True
                )
                self.fields['assignees'].help_text = "Select collaborator team members"
            else:
                self.fields['assignees'].queryset = User.objects.filter(
                    division=main_activity.project.division,
                    is_active=True
                )
                self.fields['assignees'].help_text = "Select users from division"

            # Now handle edit permissions
            if instance and not (user.is_super_admin() or instance.created_by == user):
                # Make all fields readonly for non-creators
                for field_name, field in self.fields.items():
                    if isinstance(field.widget, forms.Select):
                        field.widget.attrs['disabled'] = True
                    elif isinstance(field.widget, forms.CheckboxSelectMultiple):
                        field.widget.attrs['disabled'] = True
                    else:
                        field.widget.attrs['readonly'] = True

class MainActivityFileForm(forms.ModelForm):
    file = forms.FileField(required=False)  # <-- Add this line

    class Meta:
        model = MainActivityFile
        fields = ['file']
        widgets = {
            'file': forms.FileInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

class SubActivityFileForm(forms.ModelForm):
    file = forms.FileField(required=False)  # <-- Add this line

    class Meta:
        model = SubActivityFile
        fields = ['file']
        widgets = {
            'file': forms.FileInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }


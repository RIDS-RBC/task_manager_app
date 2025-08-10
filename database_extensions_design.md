# Database Extensions Design

## Current Structure Analysis

The current Django task manager has:
- **Division**: Organizational divisions
- **User**: Custom user model with roles and division assignment
- **Project**: Main project entity with admin assignment
- **Task**: Tasks that can be assigned to projects and users
- **ProjectFile**: File attachments for projects
- **TaskAttachment**: File attachments for tasks

## Required Extensions

### 1. Hierarchical Structure
We need to add two new models to create the hierarchy:
**Project → MainActivity → SubActivity → Task**

### 2. New Models to Add

#### MainActivity Model
```python
class MainActivity(models.Model):
    title = models.CharField(max_length=255)
    description = HTMLField(blank=True, null=True)
    code = models.CharField(max_length=20, blank=True)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='main_activities')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='planning')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='medium')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    assigned_to_admin = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    estimated_budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    actual_budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
```

#### SubActivity Model
```python
class SubActivity(models.Model):
    title = models.CharField(max_length=255)
    description = HTMLField(blank=True, null=True)
    code = models.CharField(max_length=20, blank=True)
    main_activity = models.ForeignKey(MainActivity, on_delete=models.CASCADE, related_name='sub_activities')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='planning')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='medium')
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    assigned_to_admin = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    estimated_budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    actual_budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
```

#### File Upload Models for Each Level
```python
class MainActivityFile(models.Model):
    main_activity = models.ForeignKey(MainActivity, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to='main_activity_files/')
    filename = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

class SubActivityFile(models.Model):
    sub_activity = models.ForeignKey(SubActivity, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to='sub_activity_files/')
    filename = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
```

### 3. Modifications to Existing Models

#### Task Model Modifications
- Add `sub_activity` field to link tasks to sub-activities
- Make `project` field optional since tasks will now belong to sub-activities
- Add validation to ensure tasks can only be created when sub-activity exists

```python
# Add to Task model:
sub_activity = models.ForeignKey(SubActivity, on_delete=models.CASCADE, related_name='tasks', null=True, blank=True)
```

### 4. Business Logic Rules

1. **Hierarchical Dependencies**:
   - Projects can exist independently
   - MainActivities can only exist if Project exists
   - SubActivities can only exist if MainActivity exists
   - Tasks can only exist if SubActivity exists

2. **Admin Assignment**:
   - Project admin can create MainActivities
   - MainActivity admin can create SubActivities
   - SubActivity admin can create Tasks

3. **File Uploads**:
   - Each level (Project, MainActivity, SubActivity, Task) can have description files
   - Files are stored in separate directories for each level

### 5. Database Migration Strategy

Since the client doesn't want to lose existing data:

1. **Add new models** without breaking existing relationships
2. **Add new fields** to existing models with null=True, blank=True
3. **Create data migration** to link existing tasks to new structure if needed
4. **Preserve all existing functionality** while adding new features

### 6. URL Structure

```
/projects/{project_id}/
/projects/{project_id}/main-activities/
/projects/{project_id}/main-activities/{main_activity_id}/
/projects/{project_id}/main-activities/{main_activity_id}/sub-activities/
/projects/{project_id}/main-activities/{main_activity_id}/sub-activities/{sub_activity_id}/
/projects/{project_id}/main-activities/{main_activity_id}/sub-activities/{sub_activity_id}/tasks/
```

### 7. Template Structure

- Extend existing templates to show hierarchical navigation
- Add breadcrumb navigation
- Show parent-child relationships in listings
- Maintain existing layout and styling


# Hierarchical Task Manager Extension

## Overview

This document describes the hierarchical extension added to the Django Task Manager project. The extension introduces a three-level hierarchy: **Projects → Main Activities → Sub-Activities → Tasks**, with file upload functionality at each level.

## New Features Added

### 1. Hierarchical Structure
- **Main Activities**: Top-level activities within a project
- **Sub-Activities**: Activities within a main activity
- **Tasks**: Individual tasks within sub-activities (existing tasks can still be created directly under projects)

### 2. File Upload Functionality
- Upload description files at Project, Main Activity, and Sub-Activity levels
- Supported file formats: PDF, DOC, DOCX, XLS, XLSX, PPT, PPTX, TXT, CSV, PNG, JPG, JPEG, GIF, ZIP, RAR
- File management with delete functionality

### 3. Enhanced Navigation
- Breadcrumb navigation for easy hierarchy traversal
- Intuitive UI with cards and progress indicators
- Responsive design maintained

## Database Changes

### New Models Added

#### MainActivity
- **Fields**: title, code, description, status, priority, project, assigned_to_admin, created_by, start_date, end_date, estimated_budget, actual_budget, created_at, updated_at
- **Relationships**: 
  - Belongs to Project (ForeignKey)
  - Has many SubActivities (reverse ForeignKey)
  - Has many MainActivityFiles (reverse ForeignKey)

#### SubActivity
- **Fields**: title, code, description, status, priority, main_activity, assigned_to_admin, created_by, start_date, end_date, estimated_budget, actual_budget, created_at, updated_at
- **Relationships**:
  - Belongs to MainActivity (ForeignKey)
  - Has many Tasks (reverse ForeignKey)
  - Has many SubActivityFiles (reverse ForeignKey)

#### MainActivityFile
- **Fields**: main_activity, file, description, uploaded_by, uploaded_at
- **Purpose**: Store files associated with main activities

#### SubActivityFile
- **Fields**: sub_activity, file, description, uploaded_by, uploaded_at
- **Purpose**: Store files associated with sub-activities

### Modified Models

#### Task Model
- **Added Field**: `sub_activity` (ForeignKey to SubActivity, nullable)
- **Behavior**: Tasks can now belong to either a Project directly or a SubActivity
- **Backward Compatibility**: Existing tasks remain unchanged

## URL Structure

### Main Activity URLs
```
/projects/<project_id>/main-activities/                          # List main activities
/projects/<project_id>/main-activities/create/                   # Create main activity
/projects/<project_id>/main-activities/<main_activity_id>/       # Main activity detail
/projects/<project_id>/main-activities/<main_activity_id>/edit/  # Edit main activity
/projects/<project_id>/main-activities/<main_activity_id>/delete/ # Delete main activity
```

### Sub-Activity URLs
```
/projects/<project_id>/main-activities/<main_activity_id>/sub-activities/                              # List sub-activities
/projects/<project_id>/main-activities/<main_activity_id>/sub-activities/create/                       # Create sub-activity
/projects/<project_id>/main-activities/<main_activity_id>/sub-activities/<sub_activity_id>/            # Sub-activity detail
/projects/<project_id>/main-activities/<main_activity_id>/sub-activities/<sub_activity_id>/edit/       # Edit sub-activity
/projects/<project_id>/main-activities/<main_activity_id>/sub-activities/<sub_activity_id>/delete/     # Delete sub-activity
```

### Task Creation URLs
```
/projects/<project_id>/main-activities/<main_activity_id>/sub-activities/<sub_activity_id>/tasks/create/ # Create task in sub-activity
```

### File Management URLs
```
/main-activity-files/<file_id>/delete/    # Delete main activity file
/sub-activity-files/<file_id>/delete/     # Delete sub-activity file
```

## New Templates Added

1. **main_activity_list.html** - Lists all main activities for a project
2. **main_activity_detail.html** - Shows main activity details with sub-activities
3. **main_activity_form.html** - Form for creating/editing main activities
4. **sub_activity_detail.html** - Shows sub-activity details with tasks
5. **sub_activity_form.html** - Form for creating/editing sub-activities

## Forms Added

1. **MainActivityForm** - Form for main activity creation/editing
2. **SubActivityForm** - Form for sub-activity creation/editing
3. **MainActivityFileForm** - Form for main activity file uploads
4. **SubActivityFileForm** - Form for sub-activity file uploads

## Views Added

### Main Activity Views
- `main_activity_list` - List main activities
- `main_activity_detail` - Show main activity details
- `main_activity_create` - Create new main activity
- `main_activity_edit` - Edit existing main activity
- `main_activity_delete` - Delete main activity

### Sub-Activity Views
- `sub_activity_list` - List sub-activities
- `sub_activity_detail` - Show sub-activity details
- `sub_activity_create` - Create new sub-activity
- `sub_activity_edit` - Edit existing sub-activity
- `sub_activity_delete` - Delete sub-activity

### Task Views
- `sub_activity_task_create` - Create task within sub-activity

### File Management Views
- `main_activity_file_delete` - Delete main activity files
- `sub_activity_file_delete` - Delete sub-activity files

## Permission System

### Access Control
- **Super Admins**: Full access to all functionality
- **Admins**: Can create/edit/delete main activities, sub-activities, and tasks within their division
- **Users**: Can view assigned tasks and activities, limited editing rights

### Hierarchical Permissions
- Users can only see main activities and sub-activities they're involved in
- File uploads restricted to admins and file owners
- Deletion permissions follow the same hierarchy

## Migration Information

### Migration File
- **File**: `tasks/migrations/0002_add_hierarchical_models.py`
- **Operations**:
  - Create MainActivity model
  - Create MainActivityFile model
  - Create SubActivity model
  - Create SubActivityFile model
  - Add sub_activity field to Task model
  - Create database indexes for performance

### Database Compatibility
- **Backward Compatible**: Existing data remains intact
- **No Data Loss**: All existing projects, tasks, and users preserved
- **Incremental**: New fields are nullable to support existing records

## Test Data

### Included Test Data Script
- **File**: `create_test_data.py`
- **Creates**:
  - 2 Divisions (IT Department, Marketing Department)
  - 4 Users (admin, it_admin, developer1, developer2)
  - 2 Projects (E-commerce Platform, Mobile App)
  - 3 Main Activities per project
  - 2-3 Sub-Activities per main activity
  - 1-2 Tasks per sub-activity

### Login Credentials
```
Super Admin: admin / admin123
IT Admin: it_admin / password123
Developer 1: developer1 / password123
Developer 2: developer2 / password123
```

## Usage Instructions

### Creating the Hierarchy

1. **Create a Project** (existing functionality)
2. **Create Main Activities** within the project
3. **Create Sub-Activities** within main activities
4. **Create Tasks** within sub-activities or directly under projects

### File Management

1. **Upload Files** during creation or editing of projects, main activities, or sub-activities
2. **View Files** in the respective detail pages
3. **Delete Files** using the delete buttons (admin permissions required)

### Navigation

1. Use **breadcrumb navigation** to move between hierarchy levels
2. **Cards view** provides quick overview of progress and statistics
3. **Detail pages** show comprehensive information and related items

## Technical Implementation Details

### Model Relationships
```python
Project (1) → (N) MainActivity (1) → (N) SubActivity (1) → (N) Task
Project (1) → (N) Task  # Direct relationship still supported
```

### File Storage
- Files stored in `media/` directory with organized subdirectories
- File metadata stored in database with relationships to parent objects
- Automatic file cleanup on object deletion

### Performance Optimizations
- Database indexes on frequently queried fields
- Efficient queries using select_related and prefetch_related
- Pagination for large datasets

## Deployment Notes

### Requirements
- All existing requirements maintained
- No additional dependencies required
- Compatible with existing deployment setup

### Migration Steps
1. Apply migrations: `python manage.py migrate`
2. Run test data script (optional): `python create_test_data.py`
3. Restart application server

### Configuration
- No additional configuration required
- Existing settings remain unchanged
- File upload limits controlled by Django settings

## Future Enhancements

### Potential Improvements
1. **Bulk Operations**: Mass creation/editing of activities
2. **Templates**: Activity templates for common workflows
3. **Gantt Charts**: Visual timeline representation
4. **Resource Management**: Resource allocation across activities
5. **Reporting**: Enhanced reporting with hierarchy breakdown
6. **API Endpoints**: REST API for mobile/external integrations

### Scalability Considerations
- Database indexes ensure good performance
- Hierarchical queries optimized for large datasets
- File storage can be moved to cloud storage if needed

## Support and Maintenance

### Code Organization
- Models: `tasks/models.py` (extended)
- Views: `tasks/views.py` (extended)
- Forms: `tasks/forms.py` (extended)
- URLs: `tasks/urls.py` (extended)
- Templates: `templates/tasks/` (new templates added)

### Testing
- All existing functionality preserved
- New functionality tested with sample data
- User permissions verified across hierarchy levels

### Documentation
- Code comments added for new functionality
- Model docstrings updated
- View documentation included

## Conclusion

The hierarchical extension successfully adds the requested three-level structure while maintaining full backward compatibility. The implementation follows Django best practices and integrates seamlessly with the existing codebase. Users can now organize their work in a more structured manner with Projects → Main Activities → Sub-Activities → Tasks, with file upload capabilities at each level.

The extension preserves all existing data and functionality while providing enhanced project management capabilities for better organization and tracking of complex projects.


#!/usr/bin/env python
"""
Script to create test data for the hierarchical task manager
"""
import os
import sys
import django

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'task_manager.settings')
django.setup()

from django.contrib.auth import get_user_model
from tasks.models import (
    Division, Project, MainActivity, SubActivity, Task, 
    MainActivityFile, SubActivityFile
)
from django.utils import timezone
from datetime import timedelta

User = get_user_model()

def create_test_data():
    print("Creating test data for hierarchical task manager...")
    
    # Create divisions
    division1, created = Division.objects.get_or_create(
        name="IT Department",
        defaults={
            'description': "Information Technology Department",
            'code': "IT"
        }
    )
    
    division2, created = Division.objects.get_or_create(
        name="Marketing Department", 
        defaults={
            'description': "Marketing and Communications Department",
            'code': "MKT"
        }
    )
    
    print(f"Created divisions: {division1.name}, {division2.name}")
    
    # Create users
    admin_user, created = User.objects.get_or_create(
        username="admin",
        defaults={
            'email': "admin@example.com",
            'first_name': "Admin",
            'last_name': "User",
            'role': "super_admin",
            'division': division1,
            'is_active': True,
            'is_staff': True,
            'is_superuser': True
        }
    )
    if created:
        admin_user.set_password("admin123")
        admin_user.save()
    
    it_admin, created = User.objects.get_or_create(
        username="it_admin",
        defaults={
            'email': "it.admin@example.com",
            'first_name': "IT",
            'last_name': "Admin",
            'role': "admin",
            'division': division1,
            'is_active': True
        }
    )
    if created:
        it_admin.set_password("password123")
        it_admin.save()
    
    developer1, created = User.objects.get_or_create(
        username="developer1",
        defaults={
            'email': "dev1@example.com",
            'first_name': "John",
            'last_name': "Developer",
            'role': "user",
            'division': division1,
            'is_active': True
        }
    )
    if created:
        developer1.set_password("password123")
        developer1.save()
    
    developer2, created = User.objects.get_or_create(
        username="developer2",
        defaults={
            'email': "dev2@example.com",
            'first_name': "Jane",
            'last_name': "Developer",
            'role': "user",
            'division': division1,
            'is_active': True
        }
    )
    if created:
        developer2.set_password("password123")
        developer2.save()
    
    print(f"Created users: {admin_user.username}, {it_admin.username}, {developer1.username}, {developer2.username}")
    
    # Create projects
    project1, created = Project.objects.get_or_create(
        title="E-commerce Platform Development",
        defaults={
            'description': "Development of a comprehensive e-commerce platform with modern features",
            'status': "active",
            'priority': "high",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'division': division1,
            'start_date': timezone.now().date(),
            'end_date': timezone.now().date() + timedelta(days=180),
            'estimated_budget': 150000.00
        }
    )
    
    project2, created = Project.objects.get_or_create(
        title="Mobile App Development",
        defaults={
            'description': "Development of mobile applications for iOS and Android platforms",
            'status': "planning",
            'priority': "medium",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'division': division1,
            'start_date': timezone.now().date() + timedelta(days=30),
            'end_date': timezone.now().date() + timedelta(days=120),
            'estimated_budget': 80000.00
        }
    )
    
    print(f"Created projects: {project1.title}, {project2.title}")
    
    # Create main activities for project1
    main_activity1, created = MainActivity.objects.get_or_create(
        title="Backend Development",
        project=project1,
        defaults={
            'description': "Development of backend APIs and database architecture",
            'status': "active",
            'priority': "high",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'start_date': timezone.now().date(),
            'end_date': timezone.now().date() + timedelta(days=90),
            'estimated_budget': 60000.00
        }
    )
    
    main_activity2, created = MainActivity.objects.get_or_create(
        title="Frontend Development",
        project=project1,
        defaults={
            'description': "Development of user interface and user experience components",
            'status': "planning",
            'priority': "high",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'start_date': timezone.now().date() + timedelta(days=30),
            'end_date': timezone.now().date() + timedelta(days=120),
            'estimated_budget': 50000.00
        }
    )
    
    main_activity3, created = MainActivity.objects.get_or_create(
        title="Testing and Quality Assurance",
        project=project1,
        defaults={
            'description': "Comprehensive testing of all system components",
            'status': "planning",
            'priority': "medium",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'start_date': timezone.now().date() + timedelta(days=60),
            'end_date': timezone.now().date() + timedelta(days=150),
            'estimated_budget': 25000.00
        }
    )
    
    print(f"Created main activities: {main_activity1.title}, {main_activity2.title}, {main_activity3.title}")
    
    # Create sub-activities for main_activity1 (Backend Development)
    sub_activity1, created = SubActivity.objects.get_or_create(
        title="Database Design",
        main_activity=main_activity1,
        defaults={
            'description': "Design and implement database schema and relationships",
            'status': "active",
            'priority': "high",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'start_date': timezone.now().date(),
            'end_date': timezone.now().date() + timedelta(days=20),
            'estimated_budget': 15000.00
        }
    )
    
    sub_activity2, created = SubActivity.objects.get_or_create(
        title="API Development",
        main_activity=main_activity1,
        defaults={
            'description': "Develop RESTful APIs for all system functionalities",
            'status': "planning",
            'priority': "high",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'start_date': timezone.now().date() + timedelta(days=15),
            'end_date': timezone.now().date() + timedelta(days=60),
            'estimated_budget': 30000.00
        }
    )
    
    sub_activity3, created = SubActivity.objects.get_or_create(
        title="Authentication System",
        main_activity=main_activity1,
        defaults={
            'description': "Implement user authentication and authorization system",
            'status': "planning",
            'priority': "high",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'start_date': timezone.now().date() + timedelta(days=10),
            'end_date': timezone.now().date() + timedelta(days=35),
            'estimated_budget': 15000.00
        }
    )
    
    # Create sub-activities for main_activity2 (Frontend Development)
    sub_activity4, created = SubActivity.objects.get_or_create(
        title="UI/UX Design",
        main_activity=main_activity2,
        defaults={
            'description': "Create user interface designs and user experience flows",
            'status': "planning",
            'priority': "high",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'start_date': timezone.now().date() + timedelta(days=30),
            'end_date': timezone.now().date() + timedelta(days=50),
            'estimated_budget': 20000.00
        }
    )
    
    sub_activity5, created = SubActivity.objects.get_or_create(
        title="React Components",
        main_activity=main_activity2,
        defaults={
            'description': "Develop reusable React components for the application",
            'status': "planning",
            'priority': "medium",
            'created_by': admin_user,
            'assigned_to_admin': it_admin,
            'start_date': timezone.now().date() + timedelta(days=45),
            'end_date': timezone.now().date() + timedelta(days=90),
            'estimated_budget': 25000.00
        }
    )
    
    print(f"Created sub-activities: {sub_activity1.title}, {sub_activity2.title}, {sub_activity3.title}, {sub_activity4.title}, {sub_activity5.title}")
    
    # Create tasks for sub-activities
    task1, created = Task.objects.get_or_create(
        title="Create User Table",
        sub_activity=sub_activity1,
        defaults={
            'description': "Design and create the user table with all necessary fields",
            'status': "in_progress",
            'priority': "high",
            'created_by': admin_user,
            'division': division1,
            'project': project1,
            'due_date': timezone.now() + timedelta(days=5),
            'estimated_hours': 8.0
        }
    )
    if created:
        task1.assigned_to.add(developer1)
    
    task2, created = Task.objects.get_or_create(
        title="Create Product Table",
        sub_activity=sub_activity1,
        defaults={
            'description': "Design and create the product table with relationships",
            'status': "pending",
            'priority': "high",
            'created_by': admin_user,
            'division': division1,
            'project': project1,
            'due_date': timezone.now() + timedelta(days=7),
            'estimated_hours': 6.0
        }
    )
    if created:
        task2.assigned_to.add(developer2)
    
    task3, created = Task.objects.get_or_create(
        title="Setup Database Migrations",
        sub_activity=sub_activity1,
        defaults={
            'description': "Create and test database migration scripts",
            'status': "pending",
            'priority': "medium",
            'created_by': admin_user,
            'division': division1,
            'project': project1,
            'due_date': timezone.now() + timedelta(days=10),
            'estimated_hours': 4.0
        }
    )
    if created:
        task3.assigned_to.set([developer1, developer2])  # Corrected
    
    task4, created = Task.objects.get_or_create(
        title="User Registration API",
        sub_activity=sub_activity2,
        defaults={
            'description': "Develop API endpoint for user registration",
            'status': "pending",
            'priority': "high",
            'created_by': admin_user,
            'division': division1,
            'project': project1,
            'due_date': timezone.now() + timedelta(days=20),
            'estimated_hours': 12.0
        }
    )
    if created:
        task4.assigned_to.add(developer1)
    
    task5, created = Task.objects.get_or_create(
        title="Product CRUD APIs",
        sub_activity=sub_activity2,
        defaults={
            'description': "Develop Create, Read, Update, Delete APIs for products",
            'status': "pending",
            'priority': "high",
            'created_by': admin_user,
            'division': division1,
            'project': project1,
            'due_date': timezone.now() + timedelta(days=25),
            'estimated_hours': 16.0
        }
    )
    if created:
        task5.assigned_to.add(developer2)
    
    task6, created = Task.objects.get_or_create(
        title="JWT Authentication",
        sub_activity=sub_activity3,
        defaults={
            'description': "Implement JWT-based authentication system",
            'status': "pending",
            'priority': "high",
            'created_by': admin_user,
            'division': division1,
            'project': project1,
            'due_date': timezone.now() + timedelta(days=15),
            'estimated_hours': 10.0
        }
    )
    if created:
        task6.assigned_to.add(developer1)
    
    print(f"Created tasks: {task1.title}, {task2.title}, {task3.title}, {task4.title}, {task5.title}, {task6.title}")
    
    print("\n✅ Test data creation completed successfully!")
    print("\nHierarchy created:")
    print(f"📁 Project: {project1.title}")
    print(f"  📂 Main Activity: {main_activity1.title}")
    print(f"    📋 Sub Activity: {sub_activity1.title}")
    print(f"      ✅ Task: {task1.title}")
    print(f"      ✅ Task: {task2.title}")
    print(f"      ✅ Task: {task3.title}")
    print(f"    📋 Sub Activity: {sub_activity2.title}")
    print(f"      ✅ Task: {task4.title}")
    print(f"      ✅ Task: {task5.title}")
    print(f"    📋 Sub Activity: {sub_activity3.title}")
    print(f"      ✅ Task: {task6.title}")
    print(f"  📂 Main Activity: {main_activity2.title}")
    print(f"    📋 Sub Activity: {sub_activity4.title}")
    print(f"    📋 Sub Activity: {sub_activity5.title}")
    print(f"  📂 Main Activity: {main_activity3.title}")
    print(f"📁 Project: {project2.title}")
    
    print("\nLogin credentials:")
    print("Super Admin: admin / admin123")
    print("IT Admin: it_admin / password123")
    print("Developer 1: developer1 / password123")
    print("Developer 2: developer2 / password123")

if __name__ == "__main__":
    create_test_data()


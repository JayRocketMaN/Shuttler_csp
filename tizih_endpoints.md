
# Tizih Endpoints Documentation

This document lists all the API endpoints I have built and tested on the Shuttler backend. The endpoints are divided into three sections: Authentication, Admin Management, and Passenger Features. I have also included the folder structure screenshot so anyone joining the project can understand where things are and how they work

---

## Folder Structure

Before you look at the endpoints, here is how the backend is organized. I used the Service pattern, meaning routes only handle HTTP requests, services hold the business logic, and models hold the database schema

![folder Structure](./screenshots/folder_structure.png)

N|B: I did not create a separate `admin/` folder. The admin endpoints are marked with the `@role_required('admin')` decorator on the routes themselves and this keeps the code clean and avoids duplicating logic like vehicle management into a separate folder when it does not need to be there

---

## Section 1: Authentication

These endpoints handle user registration and login for all three roles (passenger, driver, admin)

### 1.1 Register User
- Method: POST
- Endpoint: /api/v1/auth/register
- Access: Public
- Description: Registers a new user. Accepts full name, phone, email, password, and role. The password is hashed using the method in the User model

### 1.2 Login
- Method: POST
- Endpoint: /api/v1/auth/login
- Access: Public
- Description: Logs in a user by phone and password. The system checks the User table first, then the Driver table. It returns a JWT access token that contains the user's real role from the database. The role is never trusted from the request body

### 1.3 Get Profile
- Method: GET
- Endpoint: /api/v1/users/profile
- Access: Any logged-in user (JWT required)
- Description: Returns the profile of the currently logged-in user (full name, email, phone, role, status, created date)


### 1.4 Update Profile
- Method: PATCH
- Endpoint: /api/v1/users/profile
- Access: Any logged-in user (JWT required)
- Description: Allows a user to update their own full name, email, or phone. The system prevents duplicate emails and phone numbers before saving

### 1.5 Test Admin Route
- Method: GET
- Endpoint: /api/v1/auth/test-admin
- Access: Admin only (JWT + role decorator)
- Description: A simple protected route to confirm that only users with the admin role can pass the role check

***Admin Role Check***
![Admin Role Check](./screenshots/admin_role-check.png)



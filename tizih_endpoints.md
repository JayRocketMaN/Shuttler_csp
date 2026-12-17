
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

***Get User Profile***
![Get User Profile](./screenshots/getProfile.png)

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


---

## Section 2: Admin Management

These are all the admin endpoints. Every one of them requires a valid JWT and the admin role

### 2.1 Create Vehicle
- Method: POST
- Endpoint: /api/v1/vehicles
- Access: Admin only
- Description: Creates a new vehicle in the fleet. Accepts make, model, year, plate number, and capacity. The plate number must be unique. Status defaults to available

### 2.2 List Vehicles
- Method: GET
- Endpoint: /api/v1/vehicles
- Access: Admin only
- Description: Returns all vehicles in the system with their current details and status

### 2.3 Update Vehicle
- Method: PATCH
- Endpoint: /api/v1/vehicles/{vehicle_id}
- Access: Admin only
- Description: Updates a vehicle's make, model, year, plate number, capacity, or status. Only the fields provided in the request will change. Status must be available, maintenance, or out_of_service

### 2.4 Delete Vehicle
- Method: DELETE
- Endpoint: /api/v1/vehicles/{vehicle_id}
- Access: Admin only
- Description: Deletes a vehicle from the fleet. The database will reject the delete if the vehicle is referenced by an existing trip

***Admin Creates Vehicle***
![Create Vehicle](./screenshots/create_vehicle.png)


### 2.5 Create Driver
- Method: POST
- Endpoint: /api/v1/drivers
- Access: Admin only
- Description: Creates a driver profile and assigns a vehicle to them. Accepts full name, phone, email, password, license number, and vehicle_id. Passwords are hashed before saving

### 2.6 List Drivers
- Method: GET
- Endpoint: /api/v1/drivers
- Access: Admin only
- Description: Returns all drivers in the drivers table, including their assigned vehicle and status

### 2.7 Update Driver
- Method: PATCH
- Endpoint: /api/v1/drivers/{driver_id}
- Access: Admin only
- Description: Updates a driver's details or status. If a new vehicle_id is provided, the system checks that the vehicle exists before assigning it. Status must be active, suspended, or inactive

### 2.8 Delete Driver
- Method: DELETE
- Endpoint: /api/v1/drivers/{driver_id}
- Access: Admin only
- Description: Deletes a driver from the system

***Admin Creates Driver***
![Create Driver](./screenshots/driverCreation.png)

### 2.9 Create Bus Stop
- Method: POST
- Endpoint: /api/v1/bus-stops
- Access: Admin only
- Description: Creates a new bus stop. Accepts name, address, latitude, and longitude. The name must be unique

***Admin Creates busStop***
![Admin Creates busStop](./screenshots/Admin_create-busStop-creation.png)

### 2.10 Create Route
- Method: POST
- Endpoint: /api/v1/routes
- Access: Admin only
- Description: Creates a route and links it to existing bus stops in order. Accepts name, description, and a list of stop_ids. The list must contain at least two stops, and the order of the list becomes the stop_order on each route stop

***Admin Creates Route***
![Admin Creates route](./screenshots/Admin_routeCreation.png)

### 2.11 Create Trip
- Method: POST
- Endpoint: /api/v1/trips
- Access: Admin only
- Description: Schedules a trip on a route. Accepts route_id, driver_id, vehicle_id, and departure_time. Before saving, the system checks if the driver or the vehicle is already booked on another trip within one hour of the new departure time. This prevents double booking

### 2.12 List Trips
- Method: GET
- Endpoint: /api/v1/trips
- Access: Admin only
- Description: Returns all scheduled trips, ordered by departure time (newest first)

### 2.13 Update Trip
- Method: PATCH
- Endpoint: /api/v1/trips/{trip_id}
- Access: Admin only
- Description: Updates a trip's status, departure time, driver, or vehicle. If the driver, vehicle, or time is changed, the system re-runs the one-hour conflict check before saving. Status must be SCHEDULED, CANCELLED, COMPLETED, or IN_PROGRESS

### 2.14 Delete Trip
- Method: DELETE
- Endpoint: /api/v1/trips/{trip_id}
- Access: Admin only
- Description: Deletes a scheduled trip from the system

***Admin Creates/Schdule Trip***
![Admin Creates/Schdule Trip](./screenshots/admin_tripCreationCall.png)


---

## Section 3: Passenger Features

These endpoints are used by the passenger (normal user) or by anyone searching for a trip. Some require a logged-in user and some are public

### 3.1 Search Trips
- Method: GET
- Endpoint: /api/v1/trips/search?pickup=Bamenda&dropoff=Yaounde
- Access: Public
- Description: Searches for available future trips on routes that contain both the pickup stop and the dropoff stop. The search is case-insensitive and uses partial matching on the bus stop names. Note all data displayed in the return response would be send to frontend. Open for feedbacks

***Search Trip***
![Search Trip](./screenshots/tripSearch.png)

### 3.2 Create Booking
- Method: POST
- Endpoint: /api/v1/bookings
- Access: Any logged-in user (JWT required)
- Description: Creates a booking for a specific trip. Accepts trip_id, pickup_location, dropoff_location, and seat_count. The system calculates the total amount using a flat fare per seat plus an insurance fee. The booking starts with the status pending_payment

***User Books a Trip***
![Book Trip](./screenshots/User_createBooking.png)

### 3.3 Get My Bookings
- Method: GET
- Endpoint: /api/v1/bookings
- Access: Any logged-in user (JWT required)
- Description: Returns all bookings that belong to the currently logged-in user. Each booking includes the route name, departure time, pickup, dropoff, seat count, total amount, and status

### 3.4 Cancel Booking
- Method: PATCH
- Endpoint: /api/v1/bookings/{booking_id}/cancel
- Access: Any logged-in user (JWT required)
- Description: Cancels a booking that belongs to the current user. The system checks that the booking belongs to the user, that it is not already cancelled, and that the trip has not already departed before updating the status to cancelled.

***User Cancel Booked Trip***
![Cancel Trip](./screenshots/cancelBooking.png)


---

## N|B

1. I did not create a separate admin folder. The admin endpoints live in the same routes folder as the passenger endpoints, but they are protected by the role_required decorator. Please look at the decorator before adding a new endpoint, because that is how access control is handled

2. Services hold the business logic. When adding a new endpoint, put the actual logic in a service file (for example, booking_service.py) and keep the route file thin. This is why the folder structure has both routes and services

3. The trip model uses driver_id and vehicle_id, not driver_name or vehicle_number. If you need the driver's name or the vehicle's plate number, access them through the relationship (trip.driver.full_name and trip.vehicle.plate_number)

4. The search feature relies on bus stops being linked to routes through the route_stops table. If search returns nothing, check that the route has at least two stops linked in the correct order

5. Migrations must be run after any model change. Use flask db migrate and flask db upgrade in the backend folder. If a migration fails halfway, the database can be left in a broken state, so always check pgAdmin after a failure


---

## Screenshots

I have attached screenshots of the endpoints I tested in Postman/ThunderCleint/Insomnia. They are inside the screenshots folder
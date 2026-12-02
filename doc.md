# Shuttle Backend — Endpoints Reference

**Base URL (Local Testing):** `http://127.0.0.1:8082/api/v1`

> **Note:** Exact routes and request/response payloads are shown where confirmed from testing (`GET /api/v1/bookings/<int:id>`, `POST /api/v1/bookings/<int:id>/cancel`, `GET /api/v1/payments/verify/<reference>`, and `POST /api/v1/payments/webhook`), and marked `[confirm exact route/fields in codebase]` where only the action was exercised.

---

## 1. Authentication & Roles

### Register Admin
- **Endpoint:** `http://127.0.0.1:8082/api/v1/auth/register`
- **Purpose:** Registers an administrator account.

### Login Admin
- **Endpoint:** `http://127.0.0.1:8082/api/v1/auth/login`
- **Purpose:** Authenticates an administrator and issues an access token.

### Register Driver
- **Endpoint:** `http://127.0.0.1:8082/api/v1/auth/register`
- **Purpose:** Registers a driver account.

### Login Driver
- **Endpoint:** `http://127.0.0.1:8082/api/v1/auth/login`
- **Purpose:** Authenticates a driver and issues an access token.

### Register User
- **Endpoint:** `http://127.0.0.1:8082/api/v1/auth/register`
- **Purpose:** Registers a passenger/user account.

### Login User
- **Endpoint:** `http://127.0.0.1:8082/api/v1/auth/register`
- **Purpose:** Authenticates a passenger/user (e.g., `user_id: 3`) and issues a `Bearer` token for booking and payment routes.

---

## 2. Routes, Bus Stops & Trips

### Create Route
- **Endpoint:** `http://127.0.0.1:8082/api/v1/routes/`
- **Purpose:** Creates a shuttle route.

### Create Bus Stop
- **Endpoint:** `http://127.0.0.1:8082/api/v1/bus-stops/`
- **Purpose:** Creates bus stops along a route (e.g., `Omole Bus Stop`, `Ojodu Berger Bus Stop`).

### Create Trip
- **Endpoint:** `http://127.0.0.1:8082/api/v1/trips/`
- **Purpose:** Creates/schedules a trip on a route (e.g., `trip_id: 3`).

---

## 3. Bookings

### Create Booking
- **Endpoint:** `http://127.0.0.1:8082/api/v1/bookings`
- **Auth:** `Authorization: Bearer <user_token>`
- **Purpose:** Creates a booking for a trip between pickup and dropoff bus stops (e.g., `trip_id: 3`, `seat_count: 2` from `Omole Bus Stop` to `Ojodu Berger Bus Stop`), calculates segment fare via `calculate_segment_fare` (e.g., `"2360.00"`), and prevents duplicate active bookings with `409 Conflict`.

### Get Booking by ID
- **Endpoint:** `GET /api/v1/bookings/<int:id>`
- **Auth:** `Authorization: Bearer <token>`
- **Purpose:** Retrieves details for a specific booking by ID.

### Cancel Booking
- **Endpoint:** `POST /api/v1/bookings/<int:id>/cancel`
- **Auth:** `Authorization: Bearer <user_token>` (e.g., `user_id: 3` cancelling booking `4`)
- **Request Body (Optional):**
  ```json
  {
    "reason": "Passenger requested cancellation"
  }
  ```
- **Success Response (`200 OK`):**
  ```json
  {
    "booking": {
      "created_at": "2026-12-02T00:59:17.219622+00:00",
      "dropoff_location": "Ojodu Berger Bus Stop",
      "id": 4,
      "pickup_location": "Omole Bus Stop",
      "seat_count": 2,
      "status": "cancelled",
      "total_amount": "2360.00",
      "trip_id": 3,
      "updated_at": "2026-12-02T19:51:28.966704+00:00",
      "user_id": 3
    },
    "message": "Booking cancelled successfully"
  }
  ```
- **Side Effects & Behavior:**
  - Sets the booking `status` to `"cancelled"`.
  - Safely decrements/releases booked seats on the trip using `func.greatest(..., 0)`.
  - Updates the associated internal payment record status to `"refunded"` without hard-deleting the transaction row.
  - Does not call Paystack's live Refund API (`POST /api/v1/refund`) automatically(planned for a later release v2).

---

## 4. Payments & Webhooks

### Initialize Payment

* **Endpoint:** `http://127.0.0.1:8082/api/v1/payments/initialize`

* **Auth:** `Authorization: Bearer <user_token>`

* **Purpose:** Initializes a payment (`201 Created`) for a booking and produces a payment reference (e.g., `SHT-3EDF8B62396C`, amount in kobo such as `236000`) and Paystack checkout link/details.

* **Responses & Testing Notes:**

  * **Expected Initialization (`201 Created`):** `[confirm exact JSON payload returned on 201 Created; includes reference SHT-3EDF8B62396C and authorization/checkout details]`

  * **Duplicate / Active Payment Conflict (`409 Conflict`):** `[confirm exact JSON error response returned on 409 Conflict]`
* **Paystack Test Checkout & Confirmation Screenshots:**
  * **Checkout Screen (`images/paystack check.jpg`):** Paystack test checkout modal on `https://checkout.paystack.com/uwn2gtr5p3iok1u` for `chinedu.rider@shuttler.ng` showing **Pay NGN 2,360**, **TEST** badge, **Card** / **Transfer** options, test outcome selectors (**Success**, **Bank Authentication**, **Declined**), and the **Pay NGN 2,360** button.
  * **Confirmation Screen (`images/paystack confirm.jpg`):** Paystack checkout confirmation screen on `https://checkout.paystack.com/uwn2gtr5p3iok1u` displaying **Payment Successful** and **"You paid NGN 2,360 to Devs"** (`Secured by paystack`).
  * **Embedding / Sharing:** Reference `images/paystack check.jpg` and `images/paystack confirm.jpg` directly in the Markdown (`![Paystack Test Checkout](images/paystack%20check.jpg)` and `![Paystack Payment Confirmed](images/paystack%20confirm.jpg)`) or attach both files with the doc.
### Verify Payment

* **Endpoint:** `GET /api/v1/payments/verify/<reference>` (tested with `SHT-3EDF8B62396C`)

* **Auth:** `Authorization: Bearer <token>`

* **Purpose:** Verifies payment status (`200 OK`) and enforces idempotency / duplicate payment protection (`409 Conflict`).

* **Responses & Testing Notes:**

  * **Success Response (`200 OK`):** `[confirm exact JSON payload returned on 200 OK for SHT-3EDF8B62396C]`

  * **Duplicate / Already Processed (`409 Conflict`):** `[confirm exact JSON error response returned on 409 Conflict]`

### Paystack Webhook

* **Endpoint:** `POST /api/v1/payments/webhook`

* **Headers:**

  * `Content-Type: application/json`

  * `x-paystack-signature: <hmac_sha512_hex>`

* **Purpose:** Receives server-to-server Paystack event notifications (such as `charge.success` with reference `SHT-3EDF8B62396C` and amount `236000`).

* **Signature Verification:** Computes HMAC-SHA512 over the raw request body bytes using `PAYSTACK_SECRET_KEY` (loaded from `.env` in `Shuttler_cs`).

* **Responses & Testing Notes:**

  * **Valid Signature (`200 OK`):**

    ```json
    {
      "status": "received"
    }
    ```

  * **Invalid Signature (`401 Unauthorized`):**

    ```json
    {
      "error": "Invalid Paystack signature"
    }
    ```
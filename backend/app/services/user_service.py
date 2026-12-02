
from app.extensions import db
from app.models.user import User

def get_user_profile(user_id):

    user = User.query.get(user_id)

    if not user:
        return None, "user not found"

    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,

        "is_active": user.is_active,
        "created_at": user.created_at.isoformat()
    }, None


def update_user_profile(user_id, data):

    user = User.query.get(user_id)
    if not user:
        return None, "user not found"

    if 'full_name' in data:
        user.full_name = data['full_name']

    if 'email' in data:
        new_email = data['email']

        if new_email != user.email:
            existing_user = User.query.filter_by(email = new_email).first()
            if existing_user:
                return None, "this email is already use by another account"
            
            user.email = new_email

    if 'phone' in data:
        new_phone = data['phone']

        if new_phone != user.phone:
            existing_user = User.query.filter_by(phone = new_phone).first()
            if existing_user:
                return None, "this phone number is already use by another account"
            
            user.phone = new_phone

    try:

        db.session.commit()
    except Exception as e:

        db.session.rollback()
        print("DB Error: ", e)
        return None, "DB error while updating profile"

    return user, None

    pass


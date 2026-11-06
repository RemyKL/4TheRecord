def can_access_chat(user):
    """Temporary synthetic-data gate; replace with care-profile permissions in US13."""
    return user.is_authenticated and user.is_active and user.is_staff

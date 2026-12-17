"""Flask-WTF forms. Validation runs on the SERVER (the HTML attributes are
only a convenience) and every form carries a CSRF token."""
from datetime import datetime, timedelta

from flask import current_app
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (BooleanField, DateTimeLocalField, FloatField, IntegerField, PasswordField,
                     SelectField, StringField, SubmitField, TextAreaField)
from wtforms.validators import (DataRequired, Email, EqualTo, InputRequired, Length, NumberRange,
                                Optional, Regexp, ValidationError)

from .models import CATEGORIES, COLOURS, User

IMAGE_TYPES = ["jpg", "jpeg", "png", "webp"]
COLOUR_CHOICES = [("", "— Select colour —")] + [(c, c.title()) for c in COLOURS]
CATEGORY_CHOICES = [("", "— Select category —")] + CATEGORIES


def _not_future(form, field):
    if field.data and field.data > datetime.now() + timedelta(hours=1):
        raise ValidationError("Date and time cannot be in the future.")


def _strong_password(form, field):
    pw = field.data or ""
    if len(pw) < 8 or not any(c.isdigit() for c in pw) or not any(c.isalpha() for c in pw):
        raise ValidationError("Use at least 8 characters with both letters and numbers.")


class RegistrationForm(FlaskForm):
    name = StringField("Full name", validators=[DataRequired(), Length(2, 100)])
    email = StringField("College e-mail", validators=[DataRequired(), Email(), Length(max=120)])
    student_id = StringField("Student / roll number (optional)", validators=[Optional(), Length(max=30)])
    password = PasswordField("Password", validators=[DataRequired(), _strong_password])
    confirm = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password", "Passwords must match.")])
    submit = SubmitField("Create account")

    def validate_email(self, field):
        email = field.data.strip().lower()
        domain = current_app.config.get("ALLOWED_EMAIL_DOMAIN")
        if domain and not email.endswith("@" + domain):
            raise ValidationError(f"Please use your college e-mail address (@{domain}).")
        if User.query.filter_by(email=email).first():
            raise ValidationError("An account with this e-mail already exists.")


class LoginForm(FlaskForm):
    email = StringField("E-mail", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Remember me")
    submit = SubmitField("Log in")


class LostItemForm(FlaskForm):
    item_name = StringField("Item name", validators=[Optional(), Length(2, 120)],
                            render_kw={"placeholder": "e.g. Wireless earbuds"})
    category = SelectField("Category", choices=CATEGORY_CHOICES, validators=[Optional()])
    photo = FileField("Photo", validators=[FileAllowed(IMAGE_TYPES, "Images only (jpg, png, webp).")])
    description = TextAreaField("Description (optional)", validators=[Optional(), Length(max=2000)],
                                render_kw={"rows": 3, "placeholder": "Anything the photo doesn't show: stickers, "
                                                                     "scratches, what was inside…"})
    colour = SelectField("Colour", choices=COLOUR_CHOICES, validators=[Optional()])
    brand = StringField("Brand (optional)", validators=[Optional(), Length(max=60)])
    location_id = SelectField("Last seen location", coerce=int, validators=[InputRequired()])
    location_detail = StringField("Location details (optional)", validators=[Optional(), Length(max=150)],
                                  render_kw={"placeholder": "e.g. 2nd floor, near the window"})
    lost_at = DateTimeLocalField("Approximate date and time", format="%Y-%m-%dT%H:%M",
                                 validators=[DataRequired(), _not_future])
    identifying_marks = TextAreaField("Private identifying details (optional)",
                                      validators=[Optional(), Length(max=1000)],
                                      render_kw={"rows": 2, "placeholder": "e.g. name sticker inside the case, crack on left bud"})
    post_alert = BooleanField("Post an anonymous community alert", default=True)
    submit = SubmitField("Submit lost report")

    def validate(self, extra_validators=None):
        """With a photo everything else is optional (the AI fills it in).
        Without a photo we need at least the category, a name and a few words."""
        if not super().validate(extra_validators):
            return False
        if self.photo.data and getattr(self.photo.data, "filename", ""):
            return True
        ok = True
        if not self.category.data:
            self.category.errors.append("Choose a category, or add a photo so FindIT can work it out.")
            ok = False
        if not (self.item_name.data or "").strip():
            self.item_name.errors.append("Give the item a name, or add a photo.")
            ok = False
        if len((self.description.data or "").strip()) < 10:
            self.description.errors.append("Without a photo, please describe the item (at least 10 characters).")
            ok = False
        return ok


class FoundItemForm(FlaskForm):
    photo = FileField("Photo", validators=[FileAllowed(IMAGE_TYPES, "Images only (jpg, png, webp).")])
    location_id = SelectField("Where did you find it?", coerce=int, validators=[InputRequired()])
    location_detail = StringField("Location details (optional)", validators=[Optional(), Length(max=150)])
    found_at = DateTimeLocalField("When did you find it?", format="%Y-%m-%dT%H:%M",
                                  validators=[DataRequired(), _not_future])
    category = SelectField("Category", choices=CATEGORY_CHOICES, validators=[Optional()])
    item_name = StringField("Item name (optional)", validators=[Optional(), Length(max=120)])
    colour = SelectField("Colour", choices=COLOUR_CHOICES, validators=[Optional()])
    brand = StringField("Brand (optional)", validators=[Optional(), Length(max=60)])
    description = TextAreaField("Description (optional)", validators=[Optional(), Length(max=2000)],
                                render_kw={"rows": 3})
    handover_point = StringField("Where is the item now? (optional)", validators=[Optional(), Length(max=150)],
                                 render_kw={"placeholder": "e.g. With me / handed to security office"})
    finder_note = TextAreaField("Anything only the owner would know? (private, optional)",
                                validators=[Optional(), Length(max=500)],
                                render_kw={"rows": 2, "placeholder": "e.g. Spider-Man keychain, a name written inside the cap, "
                                                                    "a sticker on the back"})
    alert_id = IntegerField(validators=[Optional()])
    submit = SubmitField("Submit found report")

    def validate(self, extra_validators=None):
        ok = super().validate(extra_validators)
        if not ok:
            return False
        has_photo = bool(self.photo.data and getattr(self.photo.data, "filename", ""))
        if not has_photo and not self.category.data:
            self.category.errors.append("Choose a category, or upload a photo so FindIT can suggest one.")
            return False
        if not has_photo and not (self.description.data or self.item_name.data):
            self.description.errors.append("Without a photo, please add a short description or item name.")
            return False
        return True


class SightingForm(FlaskForm):
    location_id = SelectField("Where did you see it?", coerce=int, validators=[InputRequired()])
    seen_at = DateTimeLocalField("When?", format="%Y-%m-%dT%H:%M", validators=[DataRequired(), _not_future])
    note = TextAreaField("What did you see?", validators=[DataRequired(), Length(5, 500)],
                         render_kw={"rows": 2, "placeholder": "e.g. Saw similar black earbuds on a bench outside the library"})
    submit = SubmitField("Report sighting")


class ClaimForm(FlaskForm):
    proof = TextAreaField("Describe your item", validators=[DataRequired(), Length(5, 400)],
                          render_kw={"rows": 3, "placeholder": "What is attached to it or printed on it? Keychain, "
                                                               "stickers, logo, tag colour, a name or number written on it…"})
    submit = SubmitField("Send claim request")


class HandoverForm(FlaskForm):
    """The finder or the security desk types the owner's 4-digit code."""
    match_number = IntegerField("Match number", validators=[Optional(), NumberRange(min=1)])
    code = StringField("Owner's handover code", validators=[DataRequired(), Regexp(r"^\d{4}$", message="Enter the 4 digits.")],
                       render_kw={"inputmode": "numeric", "maxlength": 4, "autocomplete": "off", "placeholder": "4 digits"})


class PhotoSearchForm(FlaskForm):
    """Search found items with a photo of your own item (the photo is not stored)."""
    q = StringField("What did you lose?", validators=[Optional(), Length(max=100)])
    photo = FileField("Photo of your item", validators=[FileAllowed(IMAGE_TYPES, "Images only (jpg, png, webp).")])


class MessageForm(FlaskForm):
    body = TextAreaField("Message", validators=[DataRequired(), Length(1, 1000)],
                         render_kw={"rows": 2, "placeholder": "Suggest a safe public place on campus to meet…"})
    submit = SubmitField("Send")


class LocationForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired(), Length(2, 100)])
    zone = StringField("Zone / area", validators=[DataRequired(), Length(2, 60)])
    map_x = FloatField("Map X (metres)", validators=[InputRequired(), NumberRange(-10000, 10000)])
    map_y = FloatField("Map Y (metres)", validators=[InputRequired(), NumberRange(-10000, 10000)])
    description = StringField("Description", validators=[Optional(), Length(max=255)])
    submit = SubmitField("Save location")


class SettingsForm(FlaskForm):
    w_text = FloatField("Text", validators=[InputRequired(), NumberRange(0, 100)])
    w_image = FloatField("Image", validators=[InputRequired(), NumberRange(0, 100)])
    w_colour = FloatField("Colour", validators=[InputRequired(), NumberRange(0, 100)])
    w_category = FloatField("Category", validators=[InputRequired(), NumberRange(0, 100)])
    w_location = FloatField("Location", validators=[InputRequired(), NumberRange(0, 100)])
    w_time = FloatField("Time", validators=[InputRequired(), NumberRange(0, 100)])
    w_ocr = FloatField("Text on item", validators=[InputRequired(), NumberRange(0, 100)])
    high_threshold = IntegerField("High similarity threshold", validators=[InputRequired(), NumberRange(1, 100)])
    possible_threshold = IntegerField("Possible match threshold", validators=[InputRequired(), NumberRange(1, 100)])
    store_threshold = IntegerField("Minimum score to store", validators=[InputRequired(), NumberRange(0, 100)])
    duplicate_threshold = IntegerField("Duplicate detection threshold", validators=[InputRequired(), NumberRange(50, 100)])
    location_max_distance_m = IntegerField("Location distance limit (m)", validators=[InputRequired(), NumberRange(50, 10000)])
    time_window_days = IntegerField("Time window (days)", validators=[InputRequired(), NumberRange(3, 365)])
    submit = SubmitField("Save settings")

    def validate(self, extra_validators=None):
        if not super().validate(extra_validators):
            return False
        total = sum(f.data for f in (self.w_text, self.w_image, self.w_colour,
                                     self.w_category, self.w_location, self.w_time, self.w_ocr))
        if total <= 0:
            self.w_text.errors.append("At least one weight must be greater than zero.")
            return False
        if not (self.store_threshold.data <= self.possible_threshold.data < self.high_threshold.data):
            self.possible_threshold.errors.append("Need: store ≤ possible < high threshold.")
            return False
        return True

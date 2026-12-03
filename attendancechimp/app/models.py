"""
models.py — Data model for AttendanceChimp.

AttendanceChimp is an electronic class attendance tool.  Instructors create
courses and lectures; each lecture is assigned a random QR code.  Students
photograph the QR code and upload the image.  The system decodes the QR code,
matches it to a lecture, and records the attendance.

Entities
--------
- InstructorProfile   : extends Django User → instructor-specific data
- StudentProfile  : extends Django User → student-specific data
- Course          : a course taught by one instructor
- Enrollment      : junction table linking students to courses
- Lecture         : a single class meeting (has a QR-code identifier)
- QRCodeUpload    : a student's uploaded QR-code photograph
"""

from django.db import models
from django.contrib.auth.models import User
from django.utils.dateparse import parse_time
from django.utils import timezone
from PIL import Image
from pyzbar.pyzbar import decode

import logging
import string
import random
import zoneinfo


logger = logging.getLogger(__name__) # set up tracking, auditing, and debugging
                                                               # allows using logger.warning(), logger.error(), 
                                                               # logger.info(), etc. Better than print() for debuggin... 


# ---------------------------------------------------------------------------
# Helper / API functions
# ---------------------------------------------------------------------------
def qr_generator(length=32):
    '''
    Generates unique QR code string that's exactly 32 characters long.
    Args: None
    Returns (str): 32 character QR code string.
    '''
    chars = string.ascii_letters + string.digits
    elements = [random.choice(chars) for _ in range(length)]
    return "".join(elements)


def create_user_with_profile(email, user_name, password, is_student):
    '''
    Creates a Django user and a StudentProfile or InstructorProfile.
    '''
    if not (email and user_name and password):
        raise ValueError("Must fill in all fields.")
    if User.objects.filter(email = email).exists():
        raise ValueError("This email is already registered.")
    if User.objects.filter(username = user_name).exists():
        raise ValueError("This username has already been taken.")

    user = User.objects.create_user(username = user_name,
                                    email = email,
                                    password = password)
    if is_student:
        StudentProfile.objects.create(user = user)
    else:
        InstructorProfile.objects.create(user = user)
    logger.info("Created user %s (student=%s)", user_name, is_student)
    
    return user


def is_instructor(user):
    '''
    If a user has an InstructorProfile and is logged in, the 
    function will return true.
    '''
    return (user.is_authenticated and
            InstructorProfile.objects.filter(user=user).exists())


def is_student(user):
    '''Returns True if a user is logged in and has a StudentProfile.'''
    return (user.is_authenticated and
            StudentProfile.objects.filter(user=user).exists())


def create_course(user, name, start_time, end_time, days):
    '''
    Creates a Course that's taught by an instructor.
    Args: 
        user (User), name (str), start_time/end_time (str, "HH:MM"),
        days (lst[str])
    
    Returns (Course): the new course
    '''
    if not (name and start_time and end_time):
        raise ValueError("Fields can't be null")
    if not days:
        raise ValueError("Select at least one meeting day")
    start = parse_time(start_time)
    end = parse_time(end_time)
    if start is None or end is None:
        raise ValueError("Invalid time")
    if Course.objects.filter(name=name).exists():
        raise ValueError("A course with this name already exists")

    instructor = InstructorProfile.objects.get(user=user)
    return Course.objects.create(name=name, instructor=instructor,
                                 meeting_days=",".join(days),
                                 start_time=start, end_time=end)


def create_lecture(course_name, lecture_date, qrdata=None):
    '''
    Creates a Lecture for the course
    Args: 
        course_name (str)
        lecture_date (date)
    Returns (Lecture): the new lecture
    '''
    if not course_name:
        raise ValueError("Must choose a course")
    course = Course.objects.filter(name=course_name).first()
    if course is None:
        raise ValueError("No course with this name")
    qr_identifier = qrdata if qrdata else qr_generator(16)
    return Lecture.objects.create(course=course, date=lecture_date,
                                  qr_identifier=qr_identifier)


def create_qr_upload(user, image_file, lecture=None):
    '''
    Saves uploaded QR code image a student
    Args: 
        user (User), image_file (UploadedFile)
    Returns (QRCodeUpload): the new row
    '''
    if image_file is None:
        raise ValueError("No image uploaded.")
    image_file.seek(0)
    student = StudentProfile.objects.get(user=user)
    return QRCodeUpload.objects.create(student=student, image=image_file,
                                       lecture=lecture)


def get_upload_data():
    '''
    Returns lst[dict]: 
        one dict per QRCodeUpload with keys: "username" and "upload_time"
    '''
    cdt = zoneinfo.ZoneInfo("America/Chicago")
    uploads = (QRCodeUpload.objects.select_related("student__user")
               .order_by("uploaded_at"))
    return [{"username": u.student.user.username,
             "upload_time": timezone.localtime(u.uploaded_at, cdt)
                            .strftime("%Y-%m-%d %H:%M:%S")}
            for u in uploads]


def getUploadsForCourse(course):
    c = Course.objects.filter(name = course).first()
    if c is None:
        return []
    days = {d.strip().lower()[:3] for d in c.meeting_days.split(",")}
    cdt = zoneinfo.ZoneInfo("America/Chicago")

    uploads = QRCodeUpload.objects.filter(lecture__course = c)

    valid = []
    for u in uploads:
        local = timezone.localtime(u.uploaded_at, cdt)
        day = local.strftime("%a").lower()
        right_day = day in days
        right_time = c.start_time <= local.time() <= c.end_time
        if right_day and right_time:
            valid.append(u)
    return valid


def decodeQR(image):
    try:
        codes = decode(Image.open(image))
    except Exception:
        return None
    if not codes:
        return None
    return codes[0].data.decode("utf-8")


# ---------------------------------------------------------------------------
# User profiles
# ---------------------------------------------------------------------------
class InstructorProfile(models.Model):
    '''
    The instructor is a Django User, linking to the Django User table.
    Upon deleting a User (in the Django User table), a user in InstructorProfile
    is also deleted. Contains: instructor_id (PK, int) and user_id (FK, int, 
    links to User).
    '''
    instructor_id = models.AutoField(primary_key=True)
    user = models.OneToOneField(User, on_delete = models.CASCADE)

class StudentProfile(models.Model):
    '''
    The student is a Django User, linking to the Django User table.
    Upon deleting a User (in the Django User table), a user in StudentProfile
    is also deleted. Contains: student_id (PK, int) and user_id (FK, int, links
    to User).
    '''
    student_id = models.AutoField(primary_key=True)
    user = models.OneToOneField(User, on_delete = models.CASCADE)


# ---------------------------------------------------------------------------
# Course
# ---------------------------------------------------------------------------
class Course(models.Model):
    '''
    Course links to the InstructorProfile as a one-to-many relation,
    where one instructor can teach 0 to many courses. Course has attributes 
    including: course_id (PK, int), name (str), instructor_id (FK, int, links 
    to InstructorProfile), meeting_days (str), start_time (time), and end_time
    (time).
    '''
    course_id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=200)
    instructor = models.ForeignKey(InstructorProfile, on_delete=models.CASCADE)
    meeting_days = models.CharField(max_length=200)
    start_time = models.TimeField()
    end_time = models.TimeField()


# ---------------------------------------------------------------------------
# Enrollment
# ---------------------------------------------------------------------------
class Enrollment(models.Model):
    '''
    Enrollment connects StudentProfile to Course. It contains enroll_id (PK, 
    int), student_id (FK, int, links to StudentProfile) and course_id (FK, int, 
    linking to Course).
    '''
    enroll_id = models.AutoField(primary_key=True)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    course = models.ForeignKey(Course, on_delete=models.CASCADE)


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------
class Lecture(models.Model):
    '''
    Lecture contains information about the specific lecture, linking to the
    Course table. Lecture contains: lecture_id (PK, int), course_id (FK, int, links to Course), date (date), and qr_identifier (str, unique). 
    '''
    lecture_id =  models.AutoField(primary_key=True)
    course = models.ForeignKey(Course, on_delete=models.CASCADE)
    date = models.DateField()
    qr_identifier = models.CharField(max_length=64, unique=True,
                                     default=qr_generator)
        

# ---------------------------------------------------------------------------
# QR Code Upload
# ---------------------------------------------------------------------------
class QRCodeUpload(models.Model):
    '''
    QRCodeUpload has details for each upload of a QR code for individual
    lectures and students. The class contains: qr_id (PK, int), 
    student_id (FK, int, links to StudentProfile), lecture_id (FK, int, links 
    to Lecture), image (image), and uploaded_at (datetime).
    '''
    qr_id =  models.AutoField(primary_key=True)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    lecture = models.ForeignKey(Lecture, on_delete=models.SET_NULL, null=True,
                                blank=True)
    image = models.ImageField(upload_to="uploads/")
    uploaded_at = models.DateTimeField(auto_now_add=True)


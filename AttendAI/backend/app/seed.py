"""Demo data: synthetic teachers, students and 5 weeks of attendance. NO faces and NO biometric data.
Everything uses fake @example.com addresses, so no real person is ever emailed."""
import random
from datetime import timedelta

from sqlalchemy.orm import Session

from .models import Attendance, AttendanceSession, ClassRoom, Student, User, utcnow
from .security import hash_password

DEMO_LOGINS = [("admin@attendai.demo", "Admin@123", "admin"), ("teacher@attendai.demo", "Teacher@123", "teacher")]

NAMES_A = ["Aarav Sharma", "Diya Verma", "Kabir Singh", "Ananya Gupta", "Rohan Mehta", "Ishita Jain", "Vivaan Kapoor",
           "Saanvi Reddy", "Arjun Nair", "Meera Iyer", "Aditya Joshi", "Kavya Menon", "Yash Agarwal", "Riya Bansal",
           "Harsh Tiwari", "Neha Chauhan", "Karan Malhotra", "Pooja Yadav", "Dev Saxena", "Tanvi Desai",
           "Manav Bhatia", "Sneha Pillai"]
NAMES_B = ["Nikhil Rao", "Aisha Khan", "Siddharth Das", "Priya Nambiar", "Rahul Chopra", "Simran Kaur", "Varun Pandey",
           "Ira Banerjee", "Aman Thakur", "Zoya Siddiqui", "Lakshya Goel", "Mitali Shah"]
TOPICS_A = ["Intro to ML", "Linear models", "Decision trees", "Neural networks", "CNNs", "Face recognition lab",
            "Embeddings", "Model evaluation", "Regularisation", "Optimisation", "Transfer learning", "Deployment",
            "MLOps", "Project review"]
TOPICS_B = ["Sensors", "ESP32 basics", "MQTT", "Edge AI", "Camera pipelines", "Power budget", "OTA updates",
            "Dashboards", "Security", "Lab: smart attendance", "Lab: soil monitor", "Integration", "Demo prep", "Viva"]


def _slug(name: str) -> str:
    return name.lower().replace(" ", ".")


def seed(db: Session):
    if db.query(User).count():
        return
    rng = random.Random(42)
    users = {}
    for email, pw, role in DEMO_LOGINS:
        u = User(email=email, name="Demo Admin" if role == "admin" else "Dr. Meera Kulkarni", role=role,
                 password_hash=hash_password(pw))
        db.add(u)
        users[role] = u
    db.commit()
    teacher = users["teacher"]
    for code, name, names, topics, rolls in (("CSE-AIML-7", "B.Tech CSE VII - AI and ML", NAMES_A, TOPICS_A, "26"),
                                             ("IOT-LAB", "IoT Systems Lab", NAMES_B, TOPICS_B, "IOT")):
        cls = ClassRoom(code=code, name=name, teacher_id=teacher.id)
        db.add(cls)
        db.commit()
        studs, prop = [], {}
        for i, n in enumerate(names, 1):
            s = Student(class_id=cls.id, roll_no=f"{rolls}{i:03d}", name=n, email=f"{_slug(n)}@example.com")
            db.add(s)
            studs.append(s)
        db.commit()
        for s in studs:
            r = rng.random()
            prop[s.id] = 0.97 if r < 0.45 else 0.88 if r < 0.75 else 0.78 if r < 0.9 else 0.58   # a few at-risk students
        now = utcnow()
        for k, topic in enumerate(topics):
            start = (now - timedelta(days=(len(topics) - k) * 2.5)).replace(hour=9, minute=5, second=0, microsecond=0)
            se = AttendanceSession(class_id=cls.id, title=f"Lecture {k + 1}: {topic}", mode="classroom" if k % 3 else "secure",
                                   status="closed", started_at=start, ended_at=start + timedelta(minutes=55),
                                   created_by=teacher.id, notify=False)
            db.add(se)
            db.commit()
            for s in studs:
                x = rng.random()
                p = prop[s.id]
                status = "present" if x < p * 0.93 else "late" if x < p else "excused" if rng.random() < 0.15 else "absent"
                db.add(Attendance(session_id=se.id, student_id=s.id, status=status, method="demo",
                                  marked_at=start + timedelta(minutes=rng.randint(0, 25))))
            db.commit()

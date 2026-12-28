"""The shared demo account: a password-less user with sample links and clicks."""
import hashlib
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.api.routes.urls import code_exists, generate_short_code
from app.core.config import settings
from app.models.click import Click
from app.models.url import URL
from app.models.user import User

# (alias or None for a random code, target, days old, clicks, extra URL fields)
LINKS = [
    ("react-docs", "https://react.dev/learn", 29, 140, {}),
    ("py-tips", "https://docs.python.org/3/tutorial/", 26, 95, {}),
    ("mdn-grid", "https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_grid_layout", 21, 70, {}),
    (None, "https://www.sqlite.org/whentouse.html", 18, 45, {}),
    ("tailwind", "https://tailwindcss.com/docs", 15, 38, {}),
    ("limited", "https://vite.dev/guide/", 12, 25, {"max_visits": 25}),
    ("old-promo", "https://en.wikipedia.org/wiki/Special_offer", 28, 60, {"expired": True}),
    ("paused", "https://github.com/features/actions", 10, 14, {"is_active": False}),
    ("launch-week", "https://en.wikipedia.org/wiki/Product_launch", 6, 33, {"expires_in_days": 7}),
    (None, "https://en.wikipedia.org/wiki/URL_shortening", 3, 12, {}),
]

REFERRERS = [None] * 4 + ["google.com"] * 3 + ["news.ycombinator.com", "linkedin.com", "github.com", "reddit.com", "x.com"]
DEVICES = [("desktop", "Chrome")] * 3 + [("desktop", "Firefox"), ("desktop", "Safari"), ("desktop", "Edge"), ("mobile", "Chrome"), ("mobile", "Safari"), ("tablet", "Safari")]


def find_demo_user(db: Session) -> User | None:
    return db.query(User).filter(User.email == settings.DEMO_EMAIL).first()


def seed_demo(db: Session) -> int:
    """Create the demo user if needed and rebuild its links. Returns the number of links."""
    rng = random.Random(7)  # same data every run
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    user = find_demo_user(db)
    if user is None:
        user = User(email=settings.DEMO_EMAIL, username="demo")
        db.add(user)
    user.password_hash = None  # nobody can log in with a password
    user.email_verified = True
    user.role = "user"
    user.is_active = True
    db.flush()

    old = [row.id for row in db.query(URL.id).filter(URL.owner_id == user.id)]
    db.query(Click).filter(Click.url_id.in_(old)).delete(synchronize_session=False)
    db.query(URL).filter(URL.owner_id == user.id).delete(synchronize_session=False)

    for alias, target, age, clicks, extra in LINKS:
        link = URL(
            long_url=target,
            # someone may have claimed the alias after a visitor deleted the demo link
            short_code=alias if alias and not code_exists(db, alias) else generate_short_code(),
            owner_id=user.id,
            created_at=now - timedelta(days=age),
            is_active=extra.get("is_active", True),
            max_visits=extra.get("max_visits"),
            visits=clicks,
        )
        expired_days = 3 if extra.get("expired") else 0  # old-promo's clicks all happened before it expired
        if expired_days:
            link.expires_at = now - timedelta(days=expired_days)
        elif "expires_in_days" in extra:
            link.expires_at = now + timedelta(days=extra["expires_in_days"])
        db.add(link)
        db.flush()

        visitors = max(2, int(clicks * 0.6))
        for _ in range(clicks):
            # most clicks are recent: squaring pushes the random day toward 0
            day = expired_days + int((age - 1 - expired_days) * rng.random() ** 1.6)
            device, browser = rng.choice(DEVICES)
            db.add(Click(
                url_id=link.id,
                clicked_at=now - timedelta(days=day, hours=rng.randint(0, 23), minutes=rng.randint(0, 59)),
                referrer=rng.choice(REFERRERS),
                device=device,
                browser=browser,
                visitor_hash=hashlib.sha256(f"demo-{link.id}-{rng.randint(1, visitors)}".encode()).hexdigest(),
            ))
    db.commit()
    return len(LINKS)

"""Database layer shared by every feature: Base, engine, and all tables.

app/db/ imports nothing from features (only app.core.config). Features
import their tables from app.db.models.
"""

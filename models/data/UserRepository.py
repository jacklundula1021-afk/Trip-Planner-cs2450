# Finds or creates users in SQLite and turns their rows into User objects.
# The trip controller uses it for demo sign-in and app.py uses it to load the
# current user; for example, signing in again with an existing username
# retrieves the same user instead of creating a duplicate.
from models.User import User
from models.data.SQLiteRepository import SQLiteRepository


class UserRepository(SQLiteRepository):
    def get_user(self, user_id: int) -> User | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT user_id, username, name FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return User(userId=row["user_id"], username=row["username"] or "", name=row["name"])

    def find_or_create_user(self, username: str) -> User:
        with self._connection() as connection:
            # If the username already exists (ignoring case), keep that user;
            # otherwise insert one. SELECT finds the user in either case.
            connection.execute(
                """INSERT INTO users (username, name) VALUES (?, ?)
                   ON CONFLICT(username COLLATE NOCASE) DO NOTHING""",
                (username, username),
            )
            row = connection.execute(
                "SELECT user_id, username, name FROM users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
            if row is None:
                raise RuntimeError("Could not create or find the user.")
        return User(userId=row["user_id"], username=row["username"], name=row["name"])


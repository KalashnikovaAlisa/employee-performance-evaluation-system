import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Optional, Protocol

from fastapi import FastAPI, Header, HTTPException, Query


# 1. Настройки приложения и подключение к БД
DATABASE = "employee_efficiency.db"

app = FastAPI(
    title="Employee Efficiency Evaluation System",
    description="Система оценки эффективности сотрудников"
)


def get_connection():
    """Создаёт подключение к базе данных."""
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def init_database():
    """Создаёт таблицы и добавляет демонстрационные данные."""

    with get_connection() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS departments (
                department_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS employees (
                employee_id INTEGER PRIMARY KEY,
                full_name TEXT NOT NULL,
                department_id INTEGER NOT NULL,
                FOREIGN KEY (department_id)
                    REFERENCES departments(department_id)
            );

            CREATE TABLE IF NOT EXISTS work_records (
                record_id INTEGER PRIMARY KEY,
                employee_id INTEGER NOT NULL,
                work_date TEXT NOT NULL,
                planned_hours REAL NOT NULL,
                actual_hours REAL NOT NULL,
                planned_tasks INTEGER NOT NULL,
                completed_tasks INTEGER NOT NULL,
                quality_score REAL,
                FOREIGN KEY (employee_id)
                    REFERENCES employees(employee_id)
            );

            CREATE TABLE IF NOT EXISTS evaluations (
                evaluation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id INTEGER NOT NULL,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                productivity REAL,
                deadline_adherence REAL,
                quality REAL,
                total_score REAL,
                UNIQUE(employee_id, period_start, period_end),
                FOREIGN KEY (employee_id)
                    REFERENCES employees(employee_id)
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                department_id INTEGER NOT NULL,
                event_date TEXT NOT NULL
            );
        """)

        # Демонстрационные данные добавляются один раз
        count = connection.execute(
            "SELECT COUNT(*) FROM departments"
        ).fetchone()[0]

        if count == 0:
            connection.execute(
                "INSERT INTO departments VALUES (?, ?)",
                (1, "Конструкторский отдел")
            )

            connection.executemany(
                """
                INSERT INTO employees
                (employee_id, full_name, department_id)
                VALUES (?, ?, ?)
                """,
                [
                    (1, "Петров Петр", 1),
                    (2, "Иванова Анна", 1),
                    (3, "Сидоров Алексей", 1)
                ]
            )

            connection.executemany(
                """
                INSERT INTO work_records
                (employee_id, work_date, planned_hours,
                 actual_hours, planned_tasks, completed_tasks,
                 quality_score)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (1, "2026-10-01", 40, 45, 10, 9, 90),
                    (1, "2026-10-02", 20, 20, 5, 5, 95),
                    (2, "2026-10-01", 40, 38, 10, 10, 98),
                    (2, "2026-10-02", 20, 22, 5, 4, 90),
                    (3, "2026-10-01", 40, 50, 10, 7, None),
                    (3, "2026-10-02", 20, 25, 5, 4, None)
                ]
            )


init_database()

# 2. Контракт репозитория

class EvaluationRepository(Protocol):
    """Единый контракт для работы с данными оценки."""

    def get_department(self, department_id: int):
        ...

    def get_employees(self, department_id: int):
        ...

    def get_work_records(
        self,
        employee_id: int,
        period_start: str,
        period_end: str
    ):
        ...

    def save_evaluation(self, employee_id: int,
                        period_start: str, period_end: str,
                        result: dict):
        ...

    def add_audit_event(self, user_id: int,
                        action: str, department_id: int):
        ...


# 3. Реализация репозитория для SQLite

class SQLiteEvaluationRepository:
    """Реализует контракт репозитория с использованием SQLite."""

    def get_department(self, department_id: int):
        with get_connection() as connection:
            return connection.execute(
                """
                SELECT * FROM departments
                WHERE department_id = ?
                """,
                (department_id,)
            ).fetchone()

    def get_employees(self, department_id: int):
        with get_connection() as connection:
            return connection.execute(
                """
                SELECT * FROM employees
                WHERE department_id = ?
                ORDER BY full_name
                """,
                (department_id,)
            ).fetchall()

    def get_work_records(
        self,
        employee_id: int,
        period_start: str,
        period_end: str
    ):
        with get_connection() as connection:
            return connection.execute(
                """
                SELECT * FROM work_records
                WHERE employee_id = ?
                  AND work_date BETWEEN ? AND ?
                ORDER BY work_date
                """,
                (employee_id, period_start, period_end)
            ).fetchall()

    def save_evaluation(
        self,
        employee_id: int,
        period_start: str,
        period_end: str,
        result: dict
    ):
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO evaluations
                (employee_id, period_start, period_end,
                 productivity, deadline_adherence,
                 quality, total_score)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(employee_id, period_start, period_end)
                DO UPDATE SET
                    productivity = excluded.productivity,
                    deadline_adherence = excluded.deadline_adherence,
                    quality = excluded.quality,
                    total_score = excluded.total_score
                """,
                (
                    employee_id,
                    period_start,
                    period_end,
                    result["productivity"],
                    result["deadline_adherence"],
                    result["quality"],
                    result["total_score"]
                )
            )

    def add_audit_event(
        self,
        user_id: int,
        action: str,
        department_id: int
    ):
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO audit_log
                (user_id, action, department_id, event_date)
                VALUES (?, ?, ?, ?)
                """,
                (
                    user_id,
                    action,
                    department_id,
                    date.today().isoformat()
                )
            )


# 4. Доменная модель и расчёт показателей

@dataclass
class EvaluationResult:
    productivity: Optional[float]
    deadline_adherence: Optional[float]
    quality: Optional[float]
    total_score: Optional[float]


class EvaluationDomain:
    """Содержит правила расчёта показателей эффективности."""

    @staticmethod
    def calculate(records) -> EvaluationResult:

        if not records:
            return EvaluationResult(None, None, None, None)

        planned_hours = sum(
            record["planned_hours"] for record in records
        )

        actual_hours = sum(
            record["actual_hours"] for record in records
        )

        planned_tasks = sum(
            record["planned_tasks"] for record in records
        )

        completed_tasks = sum(
            record["completed_tasks"] for record in records
        )

        quality_values = [
            record["quality_score"]
            for record in records
            if record["quality_score"] is not None
        ]

        # P - производительность относительно нормативного времени.
        productivity = None
        if actual_hours > 0:
            productivity = min(
                planned_hours / actual_hours * 100,
                100
            )

        # D - доля выполненных задач от запланированных.
        deadline_adherence = None
        if planned_tasks > 0:
            deadline_adherence = min(
                completed_tasks / planned_tasks * 100,
                100
            )

        # Q - средняя оценка качества по имеющимся данным.
        quality = None
        if quality_values:
            quality = sum(quality_values) / len(quality_values)

        # Итоговая оценка рассчитывается только при наличии
        # всех трёх показателей.
        total_score = None

        if (
            productivity is not None
            and deadline_adherence is not None
            and quality is not None
        ):
            total_score = (
                0.50 * productivity
                + 0.25 * deadline_adherence
                + 0.25 * quality
            )

        return EvaluationResult(
            productivity=round(productivity, 2)
            if productivity is not None else None,

            deadline_adherence=round(deadline_adherence, 2)
            if deadline_adherence is not None else None,

            quality=round(quality, 2)
            if quality is not None else None,

            total_score=round(total_score, 2)
            if total_score is not None else None
        )

# 5. Сервис авторизации

class AuthorizationService:
    """Проверяет право пользователя на просмотр подразделения."""

    # Демонстрационное соответствие пользователей и подразделений.
    # В рабочей системе данные должны поступать из системы авторизации.
    USER_DEPARTMENTS = {
        1: [1]
    }

    def check_access(self, user_id: int, department_id: int):
        allowed_departments = self.USER_DEPARTMENTS.get(
            user_id, []
        )

        if department_id not in allowed_departments:
            raise PermissionError(
                "У пользователя нет доступа к подразделению"
            )

# 6. Сервис формирования отчёта

class EvaluationService:
    """Организует получение данных и расчёт оценок."""

    def __init__(self, repository: EvaluationRepository):
        self.repository = repository

    def calculate_department(
        self,
        department_id: int,
        period_start: str,
        period_end: str
    ):
        department = self.repository.get_department(department_id)

        if department is None:
            raise ValueError("Подразделение не найдено")

        employees = self.repository.get_employees(department_id)

        employee_results = []

        for employee in employees:
            records = self.repository.get_work_records(
                employee["employee_id"],
                period_start,
                period_end
            )

            result = EvaluationDomain.calculate(records)

            result_data = {
                "productivity": result.productivity,
                "deadline_adherence": result.deadline_adherence,
                "quality": result.quality,
                "total_score": result.total_score
            }

            # Сохраняются только оценки, для которых
            # доступны все необходимые показатели.
            if result.total_score is not None:
                self.repository.save_evaluation(
                    employee["employee_id"],
                    period_start,
                    period_end,
                    result_data
                )

            employee_results.append({
                "employee_id": employee["employee_id"],
                "full_name": employee["full_name"],
                **result_data,
                "has_complete_data": result.total_score is not None
            })

        # Средняя оценка подразделения рассчитывается
        # только по сотрудникам с полными данными.
        complete_scores = [
            item["total_score"]
            for item in employee_results
            if item["total_score"] is not None
        ]

        department_score = None
        if complete_scores:
            department_score = round(
                sum(complete_scores) / len(complete_scores),
                2
            )

        return {
            "department_id": department["department_id"],
            "department_name": department["name"],
            "period_start": period_start,
            "period_end": period_end,
            "department_score": department_score,
            "employees": employee_results
        }


# 7. Сервис аудита

class AuditService:
    """Регистрирует действия пользователей."""

    def __init__(self, repository: EvaluationRepository):
        self.repository = repository

    def log_report_creation(
        self,
        user_id: int,
        department_id: int
    ):
        self.repository.add_audit_event(
            user_id,
            "Создание аналитического отчёта",
            department_id
        )


# 8. API Router - обработка HTTP-запроса

repository = SQLiteEvaluationRepository()
authorization_service = AuthorizationService()
evaluation_service = EvaluationService(repository)
audit_service = AuditService(repository)


@app.get("/api/departments/{department_id}/report")
def get_department_report(
    department_id: int,
    start: str = Query(..., description="Начало периода YYYY-MM-DD"),
    end: str = Query(..., description="Конец периода YYYY-MM-DD"),
    x_user_id: int = Header(..., alias="X-User-Id")
):
    """Формирует аналитический отчёт по подразделению."""

    # Проверка корректности периода
    try:
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Неверный формат даты. Используйте YYYY-MM-DD"
        )

    if start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="Начало периода не может быть позже его окончания"
        )

    # Проверка прав пользователя
    try:
        authorization_service.check_access(
            x_user_id,
            department_id
        )
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error))

    # Формирование отчёта
    try:
        report = evaluation_service.calculate_department(
            department_id,
            start,
            end
        )
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))

    # Регистрация действия в журнале аудита
    audit_service.log_report_creation(
        x_user_id,
        department_id
    )

    return report
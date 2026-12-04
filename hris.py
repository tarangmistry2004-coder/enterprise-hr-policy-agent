from datetime import date

_EMPLOYEES = {
    "E1042": {"name": "Asha", "hire_date": date(2024, 3, 11), "department": "Engineering",
              "location": "India", "employment_type": "full-time",
              "pto_balance_days": 12.5, "pto_accrual_per_month": 1.5},
    "E2001": {"name": "Rahul", "hire_date": date(2026, 8, 3), "department": "Sales",
              "location": "India", "employment_type": "full-time",
              "pto_balance_days": 4.5, "pto_accrual_per_month": 1.5},
    "E3001": {"name": "Meera", "role": "hr_admin", "hire_date": date(2021, 6, 14),
              "department": "HR", "location": "India", "employment_type": "full-time",
              "pto_balance_days": 8.0, "pto_accrual_per_month": 1.5},
}

def fetch_employee(emp_id : str) -> dict :
    emp = _EMPLOYEES.get(emp_id)
    if emp is None :
        raise KeyError(f"Unknown employee {emp_id}")    
    return emp

def months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month) - (end.day < start.day)
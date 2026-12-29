employees = {
    "EMP004": {
        "name": "Alex Example",
        "department": "Training",
        "status": "ACTIVE"
    },
    "EMP001": {
        "name": "John Smith",
        "department": "Engineering",
        "status": "ACTIVE"
    },
    "EMP002": {
        "name": "Sarah Miller",
        "department": "Finance",
        "status": "ACTIVE"
    },
    "EMP003": {
        "name": "David Brown",
        "department": "Operations",
        "status": "INACTIVE"
    }
}

def lookup_employee(employee_id: str) -> dict | None:
    return employees.get(employee_id)

def validate_employee_status(employee_id: str) -> bool:
    employee = lookup_employee(employee_id)

    if employee is None:
        return False

    if employee["status"] == "ACTIVE":
        return True
    else:
        return False
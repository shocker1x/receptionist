"""Clinic facts the agent answers from (hours, prices, location). Kept tiny on purpose:
it goes into the system prompt, and a short prompt keeps time to first token low."""

CLINIC_NAME = "Bright Smile Dental"

# weekday (Mon=0) -> (open hour, close hour), 24h clock; missing = closed
HOURS = {0: (9, 17), 1: (9, 17), 2: (9, 17), 3: (9, 19), 4: (9, 17), 5: (9, 13)}
SLOT_MINUTES = 30

KNOWLEDGE = """Hours: Monday to Friday nine a m to five p m, Thursday late until seven p m,
Saturday nine a m to one p m, closed Sunday.
Address: 42 Park Street, second floor, above the pharmacy. Street parking and a metro stop two minutes away.
Prices: checkup and cleaning eighty dollars, filling from one hundred twenty dollars,
teeth whitening three hundred dollars, root canal from six hundred dollars. New patient exam is free with a cleaning.
Appointments are thirty minutes. Insurance: most major plans accepted; ask the front desk to confirm a specific plan.
Phone for urgent issues out of hours: the clinic's emergency line on the website."""

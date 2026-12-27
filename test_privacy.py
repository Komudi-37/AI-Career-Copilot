from privacy import redact_text

tests = [
    "KAVYA NAIR Kochi, Kerala | kavya@gmail.com | +91 98765 43210 | linkedin.com/in/kavya-nair",
    "Portfolio: kavya.dev | LinkedIn.com/in/Kavya",
    "Phone: (0484) 123 4567",
    "Intern, Jun 2025 - Sep 2025",
    "B.Tech 2022 - 2026 2019 - 2021",
    "Skills: Socket.io, Node.js, ASP.NET",
]
for t in tests:
    print(redact_text(t))
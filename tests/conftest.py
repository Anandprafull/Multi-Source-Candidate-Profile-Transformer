import os
import pytest
import docx

# Files we will dynamically create and clean up for pytest sessions
HERE = os.path.dirname(__file__)
FIXTURES_DIR = os.path.join(HERE, "..", "test_fixtures")

CANDIDATES_CSV = """Full Name,Email Address,Mobile Number,Current Company,Job Title,City,Country,Skills,LinkedIn,GitHub
Ada Lovelace,ada@analytical.io,+1 (415) 555-0101,Analytical Engines,Principal Engineer,San Francisco,USA,"Python, Machine Learning, SQL",https://linkedin.com/in/adalovelace,https://github.com/adalovelace
Grace Hopper,grace.hopper@navy.mil,(202) 555-0188,US Navy,Rear Admiral,Arlington,United States,"COBOL, Compilers, Leadership",,
Alan Turing,,07700 900123,Bletchley Park,Cryptanalyst,London,UK,"Cryptography, Mathematics, Computing",,https://github.com/aturing
"""

ATS_EXPORT_JSON = """{
  "candidates": [
    {
      "candidate_name": "Prafull Anand",
      "emails": ["prafull.anand@example.com"],
      "phone": "+91 98765 43210",
      "employer": "HPE",
      "designation": "Research Intern",
      "updated_at": "2024-11-02T10:00:00Z",
      "location": { "city": "Bangalore", "state": "Karnataka", "country": "India" },
      "skill_set": "Machine Learning; Deep Learning; NLP",
      "years_of_experience": 1,
      "linkedin_url": "https://www.linkedin.com/in/prafull-anand/",
      "experiences": [
        { "company": "HPE", "role": "Research Intern", "from": "2024-07", "to": "present" },
        { "company": "Unisys", "role": "Research Intern", "from": "2023-01", "to": "2024-06" }
      ]
    },
    {
      "candidate_name": "Katherine Johnson",
      "emails": ["k.johnson@nasa.gov"],
      "employer": "NASA",
      "designation": "Research Mathematician",
      "updated_at": "2024-09-15T08:30:00Z",
      "phone": "757-555-0143",
      "location": { "city": "Hampton", "state": "Virginia", "country": "USA" },
      "skill_set": "Orbital Mechanics, Mathematics, FORTRAN"
    }
  ]
}"""

EMPTY_CANDIDATE_CSV = """Full Name,Email Address
"""

LINKEDIN_GRACE_JSON = """{
  "firstName": "Prafull",
  "lastName": "Anand",
  "headline": "Computer Science Engineer | ML & AI",
  "vanityName": "prafull-anand",
  "location": { "city": "Bangalore", "country": "India" },
  "emails": ["prafull.anand@example.com"],
  "experiences": [
    {
      "company": "HPE",
      "title": "Research Intern",
      "start": "2024-07",
      "end": "present",
      "summary": "Working on AI/ML research projects."
    },
    {
      "company": "Unisys",
      "title": "Research Intern",
      "start": "2023-01",
      "end": "2024-06",
      "summary": "Developed NLP pipelines for enterprise solutions."
    }
  ],
  "educations": [
    {
      "school": "RV College of Engineering",
      "degree": "B.E.",
      "field": "Computer Science",
      "end_year": 2024
    }
  ],
  "skills": ["Python", "Machine Learning", "Deep Learning", "NLP", "PyTorch", "TensorFlow"]
}"""

MALFORMED_JSON = """{ "candidate_name": "Broken", "emails": [ 
"""

RECRUITER_NOTES_TXT = """Call notes — 2024-12-01

Spoke with Ada Lovelace (reachable at ada@analytical.io). She is currently
Chief Scientist at Babbage Computing in San Francisco. Strong on Python and
machine learning; also mentioned she's been doing a lot of distributed systems
and Rust lately. ~12 years of experience. Open to staff/principal roles.
Portfolio: https://ada.dev
"""

RESUME_TEXT_LINES = [
    "Linus Torvalds",
    "Principal Software Engineer",
    "Portland, Oregon, United States",
    "Email: linus@kernel.example   Phone: +1 503 555 0177",
    "GitHub: https://github.com/torvalds",
    "",
    "Summary:",
    "Creator and lead maintainer of large open-source systems software.",
    "",
    "Skills: C, Git, Linux, Kernel Development, Distributed Systems",
    "",
    "Experience:",
    "Linux Foundation - Fellow (2012 - present)",
    "Transmeta - Engineer (1997 - 2003)",
    "",
    "Education:",
    "University of Helsinki - MSc, Computer Science (1996)",
]

TINY_TRUNCATED = b"%PDF-1.4\n% truncated, no readable text layer\n"


def _escape_pdf(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def write_minimal_pdf(path: str, lines: list[str]) -> None:
    content_parts = ["BT", "/F1 12 Tf", "1 0 0 1 72 720 Tm", "14 TL"]
    for line in lines:
        content_parts.append(f"({_escape_pdf(line)}) Tj")
        content_parts.append("T*")
    content_parts.append("ET")
    content = "\\n".join(content_parts).encode("latin-1")

    objects = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objects.append(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
    )
    objects.append(b"<< /Length " + str(len(content)).encode() + b" >>\\nstream\\n"
                   + content + b"\\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = bytearray(b"%PDF-1.4\\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\\n".encode() + obj + b"\\nendobj\\n"
    xref_pos = len(out)
    out += f"xref\\n0 {len(objects) + 1}\\n".encode()
    out += b"0000000000 65535 f \\n"
    for off in offsets:
        out += f"{off:010d} 00000 n \\n".encode()
    out += (f"trailer\\n<< /Size {len(objects) + 1} /Root 1 0 R >>\\n"
            f"startxref\\n{xref_pos}\\n%%EOF").encode()
    with open(path, "wb") as fh:
        fh.write(out)


def write_docx(path: str, lines: list[str]) -> None:
    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(path)


@pytest.fixture(scope="session", autouse=True)
def setup_test_fixtures():
    # Keep track of files created to delete them later
    created_paths = []

    def register_and_write(filename, content, is_bytes=False):
        path = os.path.join(FIXTURES_DIR, filename)
        if not os.path.exists(path):
            if is_bytes:
                with open(path, "wb") as f:
                    f.write(content)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            created_paths.append(path)

    # 1. Create text-based fixtures
    register_and_write("candidates.csv", CANDIDATES_CSV)
    register_and_write("ats_export.json", ATS_EXPORT_JSON)
    register_and_write("empty_candidate.csv", EMPTY_CANDIDATE_CSV)
    register_and_write("linkedin_grace.json", LINKEDIN_GRACE_JSON)
    register_and_write("malformed.json", MALFORMED_JSON)
    register_and_write("recruiter_notes.txt", RECRUITER_NOTES_TXT)

    # 2. Create binary fixtures
    resume_linus_path = os.path.join(FIXTURES_DIR, "resume_linus.pdf")
    if not os.path.exists(resume_linus_path):
        write_minimal_pdf(resume_linus_path, RESUME_TEXT_LINES)
        created_paths.append(resume_linus_path)

    resume_margaret_path = os.path.join(FIXTURES_DIR, "resume_margaret.docx")
    if not os.path.exists(resume_margaret_path):
        docx_lines = [l.replace("Linus Torvalds", "Margaret Hamilton")
                       .replace("linus@kernel.example", "margaret@apollo.example")
                       .replace("+1 503 555 0177", "+1 617 555 0299")
                       .replace("https://github.com/torvalds", "https://github.com/mhamilton")
                       .replace("Principal Software Engineer", "Director of Software Engineering")
                       .replace("Portland, Oregon", "Cambridge, Massachusetts")
                       .replace("Linux Foundation - Fellow (2012 - present)", "MIT Draper Lab - Director (1965 - 1976)")
                       .replace("Transmeta - Engineer (1997 - 2003)", "NASA Apollo - Lead Software Engineer (1961 - 1965)")
                       .replace("University of Helsinki - MSc, Computer Science (1996)", "Earlham College - BA, Mathematics (1958)")
                       .replace("C, Git, Linux, Kernel Development, Distributed Systems",
                                 "Software Engineering, Systems Design, Apollo Navigation, FORTRAN")
                      for l in RESUME_TEXT_LINES]
        write_docx(resume_margaret_path, docx_lines)
        created_paths.append(resume_margaret_path)

    truncated_pdf_path = os.path.join(FIXTURES_DIR, "truncated_no_text.pdf")
    if not os.path.exists(truncated_pdf_path):
        register_and_write("truncated_no_text.pdf", TINY_TRUNCATED, is_bytes=True)

    yield

    # Clean up after tests run
    for path in created_paths:
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass

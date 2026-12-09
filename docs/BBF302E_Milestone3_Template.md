# BBF 302E Database Systems — Database Queries and Web App Development

**Milestone 3 · Fall 2026**

**Submission:** Upload the progress report to Ninova by 23:59 on December 11, 2026. Only the team leader submits.

**Instructions:** Replace italic guidance and examples with your own content. Add rows and pages as necessary. Sections 2–9 correspond directly to the Milestone 3 rubric. Complete all sections, including those without separate grading points. Report actual implementation, not only plans.

---

## 1. Team and Project Information

| Field | Details |
| --- | --- |
| Team name | |
| Project topic | |
| Team leader | |
| Team members (names and student IDs) | |
| GitHub repository URL | |
| Relational DBMS | |

---

## 2. Database Schema Implementation [20 Points]

### 2.1 Implemented Table Overview

> *List all tables from Milestone 2 and any newly added tables. Indicate actual implementation status (Implemented / Partially Implemented / Not Implemented) and the responsible member.*

| Table name | Related M2 table | Implementation status | Responsible member |
| --- | --- | --- | --- |
| *Playlist* | *Playlist* | *Implemented* | *Ayşe Yılmaz* |
| | | | |
| | | | |
| | | | |
| | | | |

### 2.2 SQL Schema Implementation

> *Provide the actual `CREATE TABLE` statements for all implemented tables, including columns, data types, keys and constraints. Include relevant `ALTER TABLE` statements if used. Identify the source SQL file(s).*

```sql
-- [Insert SQL schema implementation here]
```

### 2.3 Database Structure Evidence

> *Provide readable screenshots or DBMS outputs showing the created tables and their columns. Label each item and identify the tables shown.*

*[Insert database structure evidence here]*

### 2.4 Changes from Milestone 2

> *Explain significant changes to the approved schema and provide updated portions of the ER diagram or relational schema where relevant. If none, state “No significant changes.”*

| Affected table / component | Previous design | Implemented design | Reason for change |
| --- | --- | --- | --- |
| *Playlist* | *`name VARCHAR(50)`* | *`name VARCHAR(100)`* | *Support longer names.* |
| | | | |
| | | | |

---

## 3. Keys, Relationships, and Integrity Constraints [15 Points]

### 3.1 Implemented Keys and Relationships

> *Document the implemented primary and foreign keys, including composite keys and junction tables where applicable. Explain how the implemented relationships preserve the intended cardinalities.*

| Table | Key / column(s) | Key type | Referenced table / column |
| --- | --- | --- | --- |
| *Playlist* | *`user_id`* | *FK* | *`User(user_id)`* |
| | | | |
| | | | |
| | | | |
| | | | |

### 3.2 Integrity Constraints and Business Rules

> *Describe the implemented constraints and the business rules they enforce, including `NOT NULL`, `UNIQUE`, `CHECK` and referential actions where applicable. Refer to the SQL in Section 2 rather than repeating it.*

| Table / column | Constraint | Purpose / business rule |
| --- | --- | --- |
| *`Playlist.name`* | *`NOT NULL`* | *A playlist must have a name.* |
| | | |
| | | |
| | | |

### 3.3 Integrity Constraint Verification

> *Provide representative verification examples for important constraints. Show the SQL operation, expected behavior and actual result, with supporting output. Use test data and avoid leaving invalid or unwanted records.*

| Constraint / test | SQL operation or reference | Expected result | Actual result / evidence |
| --- | --- | --- | --- |
| *Playlist user FK* | *`INSERT` with a nonexistent `user_id`* | *Insertion rejected* | *FK error (Figure 1)* |
| | | | |
| | | | |

---

## 4. Data Population and Consistency [10 Points]

### 4.1 Data Sources and Population Methods

> *For every table, report the actual data source or generation method and row count. Include public dataset links where applicable. Explain significant differences from the M2 plan.*

| Table | Source / generation method | Planned rows (M2) | Inserted rows (M3) |
| --- | --- | ---: | ---: |
| *Playlist* | *Python Faker* | *200* | *200* |
| | | | |
| | | | |
| | | | |
| | | | |

### 4.2 Data Population Implementation

> *Explain how data was inserted or imported. Include representative `INSERT` statements, scripts or import commands and their source file paths.*

*[Insert explanation and code examples here]*

### 4.3 Data Consistency and Evidence

> *Explain how the populated data preserves relationships and constraints and supports realistic application scenarios. Include representative sample records, related-record query outputs or screenshots demonstrating consistency.*

*[Insert sample data and consistency evidence here]*

---

## 5. Flask Application Structure and Configuration [10 Points]

### 5.1 Implemented Technology Stack

> *List the technologies actually used. Python and Flask are required; SQLite and ORM usage are prohibited.*

| Component | Technology / library used |
| --- | --- |
| Back-end framework | |
| Relational DBMS | |
| Database driver | |
| Front-end technologies | |
| Template engine (if used at this stage) | |
| Additional libraries | |

### 5.2 Flask Project Structure

> *Show your actual repository directory structure and explain the purpose of the main files and modules. The following is an illustrative example, not a required structure.*

```text
project/
    app.py
    db.py
    routes/
    templates/
    static/
    sql/
    requirements.txt
```

### 5.3 Application Configuration

> *Explain how the Flask application is configured and started, including relevant dependencies and initialization code. Do not disclose passwords, secret keys or other credentials.*

*[Insert configuration explanation and relevant code here]*

---

## 6. Database Connectivity and Raw SQL Integration [15 Points]

### 6.1 Database Connection Implementation

> *Describe the database driver, connection configuration and connection management. Include the actual connection code with sensitive values removed.*

*[Insert database connection code here]*

### 6.2 Raw SQL Query Implementation

> *Document representative SQL queries actually executed through Flask. Link them to the relevant requirements and source files. Include actual SQL and Flask execution snippets, explaining their purpose and results. Use parameterized queries for user-supplied values.*

| Query ID / purpose | Related FR ID(s) | Tables involved | SQL operation | Source file |
| --- | --- | --- | --- | --- |
| *Q-01: List public playlists* | *FR-03* | *Playlist* | *SELECT* | *`routes/playlist.py`* |
| | | | | |
| | | | | |
| | | | | |

*[Insert SQL and Flask execution examples here]*

### 6.3 Database Connectivity Verification

> *Demonstrate that your Flask application successfully connects to the relational database and executes raw SQL queries. Provide screenshots or application outputs showing that data is retrieved from or modified in the database through Flask. Examples of acceptable evidence include terminal output generated by the Flask application, JSON responses from Flask endpoints, or database records displayed on a web page.*
>
> *Briefly explain which query or database operation is being demonstrated and what the output shows. Screenshots of queries executed directly in the DBMS alone are not sufficient evidence of Flask integration.*

*[Insert screenshots or application outputs with brief explanations here]*

---

## 7. Flask Routes and Application Endpoints [20 Points]

### 7.1 Implemented Routes and Endpoints

> *List the main routes and corresponding view functions, including their current implementation status. Connect each route to relevant M1 requirements and database operations.*

| Route | HTTP method | View function | FR ID(s) | DB operation | Status |
| --- | --- | --- | --- | --- | --- |
| *`/playlists`* | *GET* | *`list_playlists()`* | *FR-03* | *SELECT* | *Implemented* |
| | | | | | |
| | | | | | |
| | | | | | |
| | | | | | |

### 7.2 Route Implementation Examples

> *Include representative code snippets for the main routes and view functions. Explain how requests are handled, how raw SQL is executed (or called through a helper), and how results are returned. Cross-reference Section 6 where appropriate.*

*[Insert route code and explanations here]*

### 7.3 Application Flow and Functionality

> *Demonstrate the current application flow from user request to Flask route, database operation and application response. Include labeled screenshots or outputs showing working functionality and database effects where applicable.*
>
> *Example: `GET /playlists` → `list_playlists()` → `SELECT` query → database results → application response.*

*[Insert application flow and functionality evidence here]*

---

## 8. Progress Report and Evidence [5 Points]

*This criterion will be evaluated based on the overall completeness, clarity, organization, and readability of the report, as well as the relevance and adequacy of the SQL queries, code snippets, and screenshots provided throughout the document. The supporting evidence should clearly demonstrate the implementation progress and application functionality.*

*No additional content is required in this section, as this criterion is assessed across the entire report.*

***Please retain this section and its explanatory text in the submitted report without modification.***

---

## 9. Individual Contributions and Development Progress [5 Points]

### 9.1 Individual Contribution Summary

> *For every member, identify assigned tables and requirements, concrete implementation work completed during M3 and remaining responsibilities. Avoid generic descriptions.*

| Member | Assigned tables / FR IDs | Completed work in M3 | Remaining work |
| --- | --- | --- | --- |
| *Ayşe Yılmaz* | *Playlist / FR-01* | *Created schema and playlist creation route* | *Add songs to playlists* |
| | | | |
| | | | |
| | | | |
| | | | |
| | | | |

### 9.2 Development Evidence

> *Provide the GitHub username of each team member to enable verification of individual contributions through the repository's commit history. Ensure that all contributions are made using individual GitHub accounts and that commit messages clearly reflect the work performed.*

| Member | GitHub username | Description of contribution |
| --- | --- | --- |
| *Ayşe Yılmaz* | *[username]* | *Implemented Playlist schema and route…* |
| | | |
| | | |
| | | |
| | | |
| | | |

---

## 10. Pre-Submission Checklist

- [ ] All required tables and columns are implemented.
- [ ] Keys, relationships and integrity constraints are implemented and supported by evidence.
- [ ] The database contains sufficient, realistic and consistent data.
- [ ] The Flask application is organized and configured.
- [ ] Flask successfully connects to the relational database and executes raw SQL (no ORM or SQLite).
- [ ] The main routes and endpoints support the basic application flow.
- [ ] Relevant SQL queries, code snippets and screenshots are included.
- [ ] Significant changes from M2 are explained.
- [ ] Individual contributions are documented with development evidence.
- [ ] Current implementation status and remaining work are clearly stated.
- [ ] All guidance text and example rows have been removed.

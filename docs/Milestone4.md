BBF 302E · Milestone 4 · Team: __________________

# BBF 302E Database Systems

# Final Project Report

Milestone 4 · Fall 2026

Submission: Upload the final report to Ninova by 23:59 on December 22, 2026. Only the team leader submits.

Instructions: Replace gray italic guidance and examples with your own content. Add rows and pages as necessary. Sections 2–6 correspond directly to the Milestone 4 Report rubric. Complete all sections, including those without separate grading points. Document the final implemented system. Include all relevant technical details, actual SQL queries, code snippets, readable screenshots and outputs in the corresponding sections. Label and explain evidence and identify relevant source files.

# 1. Team and Project Information

| Field                                | Details |
|--------------------------------------|---------|
| Team name                            |         |
| Project topic                        |         |
| Team leader                          |         |
| Team members (names and student IDs) |         |
| GitHub repository URL                |         |
| Relational DBMS                      |         |

# 2. Project Overview and Database Design Documentation \[3 Points\]

## 2.1 Project Overview

*Describe the project purpose, scope, target users, user roles and main implemented features. Summarize fulfillment of functional and non-functional requirements and identify any incomplete features honestly.*

*\[Insert project overview here\]*

## 2.2 Conceptual ER Diagram (Chen/EER Notation)

*Provide the complete conceptual ER diagram using Chen/EER notation (rectangles for entities, ellipses for attributes, diamonds for relationships). Show key attributes, cardinalities and participation constraints. Include ISA (specialization/generalization), weak entities, composite and multivalued attributes where applicable. The Conceptual ER Diagram is mandatory for all groups, regardless of whether the optional Crow’s Foot diagram in Section 2.3 is included.*

*\[Insert conceptual ER diagram here\]*

## 2.3 Relational Database Diagram (Crow’s Foot Notation) – Optional

*If you have prepared a relational database diagram using Crow’s Foot notation, you may include it here as an additional diagram. Show all implemented tables, columns, data types, primary and foreign keys, junction tables, cardinalities, and optional/mandatory relationships.*

*This diagram is optional and cannot replace the mandatory Conceptual ER Diagram (Chen/EER Notation) required in Section 2.2. Including or omitting the Crow’s Foot diagram will neither earn additional points nor result in any point deductions.*

*All submitted diagrams must be readable and consistent with the final implemented database. Use additional pages or enlarged views if necessary.*

*\[Insert relational database diagram here, if applicable.\]*

## 2.4 ER-to-Relational Mapping and Final Schema

*Explain how all entities and relationships map to relational tables, including junction tables, keys and constraints. Provide the complete final relational schema with columns, data types, PKs, FKs and relevant constraints (SQL DDL or equivalent complete schema). Include at least 10 meaningful related tables and supporting database structure evidence. Explain the mapping from the Conceptual ER Diagram in Section 2.2 to the final relational schema, including ISA mapping where applicable.*

| ER component                  | Resulting table(s) | Mapping explanation                         |
|-------------------------------|--------------------|---------------------------------------------|
| *User creates Playlist (1:N)* | *User, Playlist*   | *Playlist.user_id references User.user_id.* |
|                               |                    |                                             |
|                               |                    |                                             |

*\[Insert final relational schema, SQL and database structure evidence here\]*

## 2.5 Changes from Previous Milestones

*Explain significant changes to requirements, design or implementation and their reasons. State “No significant changes” if applicable.*

| Component | Previous version | Final version | Reason |
|-----------|------------------|---------------|--------|
|           |                  |               |        |
|           |                  |               |        |

# 3. Normalization Documentation \[3 Points\]

## 3.1 Functional Dependencies and Keys

*For every final relation, identify its attributes, candidate keys and relevant non-trivial functional dependencies based on business rules, not merely sample data. Identify prime attributes where relevant.*

| Relation   | Candidate key(s) | Functional dependencies                  |
|------------|------------------|------------------------------------------|
| *Playlist* | *playlist_id*    | *playlist_id → user_id, name, is_public* |
|            |                  |                                          |
|            |                  |                                          |

## 3.2 Normal Form Analysis

*Demonstrate that each final relation satisfies at least 3NF (or BCNF). Explain 1NF, 2NF and 3NF conditions and, if claiming BCNF, show that every determinant is a candidate key. Justify the highest normal form claimed for each relation.*

| Relation | Normal form | Justification |
|----------|-------------|---------------|
|          |             |               |
|          |             |               |

## 3.3 Normalization Process 

*For relations requiring decomposition, show the original schema, problematic dependencies, decomposition steps and final relations with keys. Explain lossless join and whether dependencies are preserved. If no decomposition was needed, explain why based on Section 3.2.*

*\[Insert normalization steps and explanations here\]*

# 4. SQL Queries and CRUD Documentation \[3 Points\]

## 4.1 CRUD Operations

*Document the implemented Create, Read, Update and Delete operations covering the main entities and functional requirements. Each member should demonstrate experience with all four operations. Identify user roles, routes, affected tables and responsible members. Explain any operation that is not applicable.*

| Operation / FR ID         | C/R/U/D | Role / route             | Tables     | Responsible member |
|---------------------------|---------|--------------------------|------------|--------------------|
| *Create playlist / FR-01* | *C*     | *User / POST /playlists* | *Playlist* | *Ayşe Yılmaz*      |
|                           |         |                          |            |                    |
|                           |         |                          |            |                    |

## 4.2 CRUD Implementation and Evidence

*For each documented operation, provide the actual raw SQL, relevant Flask code or source references, input and expected result, and labeled screenshots showing application behavior and database effects. Explain validation, error handling and consistency on failure. Inserts, updates and deletes must be performed through the application, not manual DBMS edits. Repeat the following block as needed.*

*\[Operation / FR ID / SQL / implementation explanation / screenshots and results\]*

## 4.3 Complex SQL Queries

*Document all implemented complex queries, linked to the planned scenarios and requirements. Explain any changes from M2. Include joins, aggregation, grouping, filtering or nested queries where appropriate.*

| Query ID / purpose | Related FR ID | Tables / SQL techniques | Responsible member |
|--------------------|---------------|-------------------------|--------------------|
|                    |               |                         |                    |
|                    |               |                         |                    |

## 4.4 Complex Query Implementation and Evidence

*For each query, provide actual SQL, explain its logic, inputs and expected output, and include actual results and application screenshots showing its use. Identify the relevant route or source file. Repeat for each query.*

*\[Query ID / SQL / explanation / actual output and application evidence\]*

# 5. Flask Architecture and Application Documentation \[3 Points\]

## 5.1 Technology Stack and Project Structure

*List the actual technologies, database driver and dependencies. Show the repository directory tree and explain the main modules, blueprints (if used), templates, static files and SQL scripts. Python and Flask are mandatory; SQLite and ORM usage are prohibited.*

*\[Insert stack and project structure here\]*

## 5.2 Database Connectivity and Raw SQL Integration

*Explain connection configuration and management, parameterized queries, transaction handling where relevant, and error handling. Include representative actual connection and execution code with secrets removed. Cross-reference Section 4 rather than repeating SQL.*

*\[Insert code and explanation here\]*

## 5.3 Routes, Pages and Database Operations

*List all implemented application routes/pages, HTTP methods, view functions, relevant requirements, access roles and database operations or query references.*

| Route / method     | View function / page              | FR ID / role   | DB operation / query ID |
|--------------------|-----------------------------------|----------------|-------------------------|
| */playlists (GET)* | *list_playlists / playlists.html* | *FR-02 / User* | *SELECT / Q-01*         |
|                    |                                   |                |                         |
|                    |                                   |                |                         |

## 5.4 Web Interface and Integrated Application Flow

*Explain how Jinja templates, HTML forms, routes, view functions and raw SQL work together. Include labeled screenshots of the final interface and main workflows, showing how users interact with the database. Cross-reference CRUD evidence where appropriate.*

*\[Insert UI screenshots and workflow explanations here\]*

## 5.5 Authentication and Authorization

*Describe login, registration where applicable, password handling, session management, user roles and protected routes. Provide relevant code and screenshots demonstrating allowed and denied access. Explain any non-applicable feature.*

*\[Insert implementation and evidence here\]*

# 6. Setup Instructions, Challenges, and Report Quality \[3 Points\]

## 6.1 Setup and Run Instructions

*Provide reproducible instructions from a fresh clone: prerequisites and versions, dependency installation (e.g., requirements.txt), environment configuration without secrets, database creation and schema scripts, data population scripts and commands, and steps to start and access Flask. Include test account setup and verification steps where applicable. Identify exact repository paths and execution order.*

*\[Insert step-by-step commands and explanations here\]*

## 6.2 Final Data Population

*Describe the final data sources or generation methods, actual row counts and how data consistency is maintained. Provide dataset links where applicable and identify scripts used to reproduce the data.*

| Table | Source / method | Actual rows | Script / consistency notes |
|-------|-----------------|-------------|----------------------------|
|       |                 |             |                            |
|       |                 |             |                            |

## 6.3 Challenges and Solutions

*Explain meaningful technical challenges encountered during development, how they were addressed and any remaining limitations.*

| Challenge | Solution / design decision | Result / remaining limitation |
|-----------|----------------------------|-------------------------------|
|           |                            |                               |
|           |                            |                               |

## 6.4 Report Quality

This criterion is assessed across the entire report based on completeness, clarity, professional organization, readability and adequacy of supporting evidence. No additional content is required here. Please retain this explanatory text without modification.

# 7. Individual Contributions

*Identify each member’s actual contributions across the project, including assigned tables, requirements, CRUD operations, complex queries and implementation work. Provide individual GitHub usernames so contributions can be verified. Ensure the repository is accessible to the assigned TA and up to date. Add your assigned TA as a collaborator and ensure access before the submission deadline. The repository must contain the complete final source code and setup files. No commits or code modifications are allowed after December 22, 2026, at 23:59.*

| Member / student ID | GitHub username | Tables / FR IDs | Implemented work / query IDs |
|---------------------|-----------------|-----------------|------------------------------|
|                     |                 |                 |                              |
|                     |                 |                 |                              |
|                     |                 |                 |                              |
|                     |                 |                 |                              |
|                     |                 |                 |                              |

# 8. Pre-Submission Checklist

☐ The mandatory Conceptual ER Diagram (Chen/EER Notation) is complete and consistent with the final implemented database.

☐ Normalization is justified for every relation; decomposition is explained where required.

☐ All main CRUD operations and complex queries are documented with actual SQL and evidence.

☐ Flask architecture, routes, Jinja interface and database interactions are documented.

☐ Authentication and authorization are documented where applicable.

☐ Setup, database creation, data population and run instructions are reproducible.

☐ Python and Flask are used; no SQLite or ORM is used.

☐ Significant changes, challenges and solutions are explained.

☐ Individual contributions and GitHub usernames are documented. Assigned TA has repository access before the deadline.

☐ Screenshots, SQL outputs and code are readable, labeled and explained.

☐ Final source code and setup files are complete in GitHub; no changes or commits after the deadline.

☐ All guidance text and example rows are removed, except Section 6.4.

BBF 302E · Milestone 4 · Fall 2026

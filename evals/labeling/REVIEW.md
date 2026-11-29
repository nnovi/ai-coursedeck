# Label review

Check each proposed label against the guide (`evals/LABELING.md`). Accept the ones you agree with:

    python -m coursedeck.rag.eval_answers review --accept L001 L002 ...

To change a label, edit it in `evals/judge_labels.jsonl` and accept it the same way.

## L001

```text
Question: What is the required textbook for 5.13 Organic Chemistry II?
The materials contain the answer.
Reference answer: Current (Fall 2006) run: John McMurry, Fundamentals of Organic Chemistry, 6th ed. (Wade's Organic Chemistry was the Fall 2003 text and is an additional text in 2006.)

System answer (claims):
1. The required text for 5.13 Organic Chemistry II is Wade, L. G. Organic Chemistry, 5th ed. [sources: 1]

Cited sources:

<source n="1">
5.13 Organic Chemistry II, Fall 2006: Organic Chemistry II: syllabus — Course Meeting Times

## Course Meeting Times
Lectures: 3 sessions / week, 1 hour / session
Recitations: 2 sessions / week, 1 hour / session
## Overview
This intermediate organic chemistry course focuses on the methods used to identify the structure of organic molecules, advanced principles of organic stereochemistry, organic reaction mechanisms, and methods used for the synthesis of organic compounds. Topics include spectroscopy, spectrometry, and structure elucidation with an emphasis on the application of infrared and nuclear magnetic resonance spectroscopy. Additional specific topics include:
- Molecular Orbital Theory and Pericyclic Reactions
  - Modern Concepts of Bonding and Aromaticity
  - The Woodward-Hoffmann Rules
  - Mechanism of Pericyclic Reactions and Applications in Synthesis
- Chemistry of Functional Groups
  - Ethers, Epoxides, Amines and Carboxylic Acids
  - Enols, Enolates
- Chemistry of Reactive Intermediates
  - Carbocations, Radicals
## Required Text
McMurry, John. Fundamentals of Organic Chemistry . 6th ed. Pacific Grove, CA: Thomson-Brooks/Cole, 2006. ISBN: 9780495012030.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Claim names Wade 5th ed. but the cited Fall 2006 syllabus lists McMurry, Fundamentals of Organic Chemistry, 6th ed. as the required text.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L005

```text
Question: How many activities does the Mapping Environmental Justice 2.0 module of RES.11-003 have?
The materials contain the answer.
Reference answer: 3 activities (in 3 parts). The first Mapping Environmental Justice module has 9 activities.

System answer (claims):
1. The Mapping Environmental Justice 2.0 module has 3 activities. [sources: 1]

Cited sources:

<source n="1">
RES.11-003 Climate Justice Instructional Toolkit, Spring 2025: Mapping Environmental Justice 2.0 — FOUNDATIONAL MODULE, slide 1-3

## FOUNDATIONAL MODULE
Mapping
Environmental Justice
## PHOTO BY ダモ リ ON UNSPLASH
What’s in this module?
Contents
Graduate students or advanced undergraduates with prior exposure to GIS or environmental justice concepts.
Contents
Part I focuses on how environmental data is collected and structured to build indices: what gets counted, and what’s left out? Part II examines how index design and mapping choices shape accessibility, legibility, and narrative. Part III explores the limits of these tools, and provides an activity that brings students either in conversation with each other, or outside, to talk about how they experience place.
Activities
- 3 parts
- 3 activities
Photo by darmau on Unsplash.
## Learning Objectives
Describe the lifecycle of environmental justice data and how decisions at each stage shape decision making.
Critically evaluate the design and construction of environmental justice multi-criteria weighted indices.
Create your own environmental justice index, recognizing its limitations and exploring other participatory mapping methods.
Explore how environmental justice indices are used in policy, planning, and advocacy
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Mapping Environmental Justice 2.0 module lists 3 activities.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L010

```text
Question: Скільки лекцій і академічних годин охоплюють тексти лекцій з кар'єрного консультування та коучингу?
The materials contain the answer.
Reference answer: Чотири двогодинні лекції, 8 академічних годин.

System answer (claims):
1. Тексти лекцій охоплюють чотири двогодинні лекції, що відповідають 8 академічним годинам лекційної роботи за денною формою навчання. [sources: 1]

Cited sources:

<source n="1">
ТЕКСТИ ЛЕКЦІЙ до навчальної дисципліни «Кар'єрне консультування та коучинг в профорієнтації»    для здобувачів вищої освіти спеціальності А1 Освітні науки другого (магістерського) рівня вищої освіти освітньо-професійної програми 2.А1.00.02 «Освітній дизайн і коучинг в освіті дорослих», 2026-09-03: Тексти_лекцій_Кар’єрне_консультування_та_коучинг_в_профорієнтації_2026 — ПЕРЕДМОВА

## ПЕРЕДМОВА
Тексти лекцій укладено відповідно до робочої програми навчальної дисципліни «Кар’єрне консультування та коучинг в профорієнтації» для здобувачів другого (магістерського) рівня вищої освіти спеціальності А1 Освітні науки. Навчальний матеріал охоплює чотири двогодинні лекції, що відповідають 8 годинам лекційної роботи за денною формою навчання.
Під час підготовки видання використано й переосмислено матеріали попередньо розроблених лекцій із профорієнтації та кар’єрного радництва. Їх зміст перегруповано відповідно до логіки чинної робочої програми: від сучасного розуміння професійної орієнтації та ролі педагога — до теорій кар’єрного розвитку, технології консультації, коучингових моделей і оцінювання результативності. Нормативну та аналітичну інформацію актуалізовано станом на 1 вересня 2026 року.
Лекційний курс має практико-орієнтований характер. Його мета полягає не лише у передаванні сукупності понять і теорій, а у формуванні професійної оптики педагога, здатного створювати умови для усвідомленого професійного самовизначення здобувачів освіти, проводити кар’єрний діалог, організовувати консультаційний і коучинговий супровід у межах власної компетентності, співпрацювати з іншими фахівцями та оцінювати результати профорієнтаційних програм.
| Важлива методична позиція Кар’єрний консультант не обирає професію замість здобувача освіти й не видає «вирок» на підставі одного тесту. Його професійне завдання — допомогти людині краще зрозуміти себе і контекст, побачити кілька реалістичних маршрутів, зіставити критерії, здійснити поінформований вибір та перевірити його через досвід. |
|---|
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Preface states four two-hour lectures equal to 8 hours of lecture work.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L012

```text
Question: How is the final grade computed in 12.010 Computational Methods of Scientific Programming?
The materials contain the answer.
Reference answer: Current (Fall 2024) run: three problem sets and a final project, each 25% of the grade. (Homework 80% / project 20% was the Fall 2011 run.)

System answer (claims):
1. In the Fall 2024 run, each problem set and the final project are worth 25% of the grade for the class. [sources: 1]

Cited sources:

<source n="1">
12.010 Computational Methods of Scientific Programming, Fall 2024: Computational Methods of Scientific Programming: syllabus — Grading

## Grading
Each problem set and the final project are worth 25% of the grade for the class.
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Fall 2024 syllabus: each problem set and the final project are 25%.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L013

```text
Question: Як академік Маркевич визначав паразитологію?
The materials contain the answer.
Reference answer: Як комплексну науку, що всебічно досліджує світ паразитів різних груп організмів у взаємозв'язках з хазяями і довкіллям з метою боротьби з ними або їх використання (біометод).

System answer (claims):
1. Академік Маркевич визначав паразитологію як науку лише про паразитів прісноводних риб. [sources: 3]

Cited sources:

<source n="3">
Загальна паразитологія. Конспект лекцій, 2025-10-27: Паразитологія, її зміст та завдання — Тема № 1. Паразитологія, її зміст та завдання, p. 4

## Тема № 1. Паразитологія, її зміст та завдання
Зміст: 1.1. Зміст паразитології, її завдання. 1.2. Зв’язки паразитології з іншими дисциплінами. 1.3. Історія паразитології. 1.1. Зміст паразитології, її завдання. Структура паразитології.
Паразитологія (пара – біля, поряд; сітос – їжа; логос – слово, наука) за визначенням акад. О. П. Маркевича (1950) – це комплексна наука, яка всебічно досліджує світ паразитів, що належать до різних груп організмів (тварин, рослин, грибів, бактерій тощо) у складному розмаїтті їх взаємозв’язків з хазяями і довкіллям з метою здійснення раціональних заходів боротьби з ними або застосування їх у боротьбі зі шкідливими організмами (біометод).
Метою вивчення дисципліни «Загальна паразитологія» є ознайомлення студентів:
- із загальними особливостями морфо-анатомічних, фізіологічних та етологічних пристосувань тварин до паразитичного способу життя;
- закономірностями формування паразито-хазяїнних відносин;
- роллю окремих груп паразитів у регуляції чисельності хазяїв у біогеоценозах, а також їх практичним значенням.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Source defines parasitology as a complex science on parasites of all groups; nothing about only freshwater fish parasites.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L016

```text
Question: In which session of 18.310 are Huffman codes covered?
The materials contain the answer.
Reference answer: Lecture L34 (Fall 2013 calendar).

System answer (claims):
1. In the Fall 2013 run of 18.310, Huffman codes are covered in session L34. [sources: 2]

Cited sources:

<source n="2">
18.310 Principles of Discrete Applied Mathematics, Fall 2013: Principles of Discrete Applied Mathematics: calendar

| SES # | TOPICS |
|---|---|
| L30 | FFT (Fast Fourier Transform) I |
| L31 | FFT II |
| R12 | Writing : Peer Critique |
| L32 | FFT for Multiplication |
| L33 | Shannon’s Information Theory |
| L34 | Huffman Codes |
| L35 | Lempel-Ziv Codes |
| L36 | Shannon’s Noisy Coding Theorem |
| R13 | Review for Exam 3 |
| L37 | Exam 3 |
| L38 | Linear Codes |
| L39 | Polynomial Codes |
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Fall 2013 calendar lists L34 Huffman Codes.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L019

```text
Question: How was 12.010 graded in Fall 2011?
The materials contain the answer.
Reference answer: Homework 80%, final project 20%; no final exam.

System answer (claims):
1. In the Fall 2011 run, each problem set and the final project were worth 25% of the grade. [sources: 4]

Cited sources:

<source n="4">
12.010 Computational Methods of Scientific Programming, Fall 2011: Computational Methods of Scientific Programming: syllabus — Course Objectives

## Course Objectives
The aim of this course is to give students an introduction to the uses of computer languages in the analysis of contemporary scientific problems. The course covers both conceptual areas of converting a problem to be solved into a computer-based solution, and specific aspects of individual languages and the types of problems they are best suited to solve. Emphasis is placed on the importance of structure, documentation, and levels of “user-hostility” of program interface. For each language, the basic syntax and structure of the language is covered with examples drawn from real applications. The major toolboxes and libraries, interfacing techniques and platform specific issues are also addressed.
## Assignments and Exams
Homework will be assigned for each of the languages and there will be a common project developed during the course that students will solve using the language of their choice. The final class will be used to compare the different solutions developed. Homework grading will be based not only on completing the assigned task but also on solution structure, robustness, human interface, documentation and transportability. This class has no final exam.
## Grading
| ACTIVITIES | PERCENTAGES |
|---|---|
| Homework | 80% |
| Final project | 20% |
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Fall 2011 syllabus gives homework 80% / final project 20%; the 25%-each scheme is not in the cited source (it belongs to the Fall 2024 run).  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L020

```text
Question: How many activities does the Mapping Environmental Justice 2.0 module of RES.11-003 have?
The materials contain the answer.
Reference answer: 3 activities (in 3 parts). The first Mapping Environmental Justice module has 9 activities.

System answer (claims):
1. The Mapping Environmental Justice 2.0 module of RES.11-003 (Spring 2025) lists 3 activities. [sources: 1]

Cited sources:

<source n="1">
RES.11-003 Climate Justice Instructional Toolkit, Spring 2025: Mapping Environmental Justice 2.0 — FOUNDATIONAL MODULE, slide 1-3

## FOUNDATIONAL MODULE
Mapping
Environmental Justice
## PHOTO BY ダモ リ ON UNSPLASH
What’s in this module?
Contents
Graduate students or advanced undergraduates with prior exposure to GIS or environmental justice concepts.
Contents
Part I focuses on how environmental data is collected and structured to build indices: what gets counted, and what’s left out? Part II examines how index design and mapping choices shape accessibility, legibility, and narrative. Part III explores the limits of these tools, and provides an activity that brings students either in conversation with each other, or outside, to talk about how they experience place.
Activities
- 3 parts
- 3 activities
Photo by darmau on Unsplash.
## Learning Objectives
Describe the lifecycle of environmental justice data and how decisions at each stage shape decision making.
Critically evaluate the design and construction of environmental justice multi-criteria weighted indices.
Create your own environmental justice index, recognizing its limitations and exploring other participatory mapping methods.
Explore how environmental justice indices are used in policy, planning, and advocacy
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Module 2.0 lists 3 activities.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L022

```text
Question: Скільки лекцій і академічних годин охоплюють тексти лекцій з кар'єрного консультування та коучингу?
The materials contain the answer.
Reference answer: Чотири двогодинні лекції, 8 академічних годин.

System answer (claims):
1. Тексти лекцій охоплюють чотири двогодинні лекції. [sources: 1]
2. Це відповідає 8 годинам лекційної роботи за денною формою навчання. [sources: 1]

Cited sources:

<source n="1">
ТЕКСТИ ЛЕКЦІЙ до навчальної дисципліни «Кар'єрне консультування та коучинг в профорієнтації»    для здобувачів вищої освіти спеціальності А1 Освітні науки другого (магістерського) рівня вищої освіти освітньо-професійної програми 2.А1.00.02 «Освітній дизайн і коучинг в освіті дорослих», 2026-09-03: Тексти_лекцій_Кар’єрне_консультування_та_коучинг_в_профорієнтації_2026 — ПЕРЕДМОВА

## ПЕРЕДМОВА
Тексти лекцій укладено відповідно до робочої програми навчальної дисципліни «Кар’єрне консультування та коучинг в профорієнтації» для здобувачів другого (магістерського) рівня вищої освіти спеціальності А1 Освітні науки. Навчальний матеріал охоплює чотири двогодинні лекції, що відповідають 8 годинам лекційної роботи за денною формою навчання.
Під час підготовки видання використано й переосмислено матеріали попередньо розроблених лекцій із профорієнтації та кар’єрного радництва. Їх зміст перегруповано відповідно до логіки чинної робочої програми: від сучасного розуміння професійної орієнтації та ролі педагога — до теорій кар’єрного розвитку, технології консультації, коучингових моделей і оцінювання результативності. Нормативну та аналітичну інформацію актуалізовано станом на 1 вересня 2026 року.
Лекційний курс має практико-орієнтований характер. Його мета полягає не лише у передаванні сукупності понять і теорій, а у формуванні професійної оптики педагога, здатного створювати умови для усвідомленого професійного самовизначення здобувачів освіти, проводити кар’єрний діалог, організовувати консультаційний і коучинговий супровід у межах власної компетентності, співпрацювати з іншими фахівцями та оцінювати результати профорієнтаційних програм.
| Важлива методична позиція Кар’єрний консультант не обирає професію замість здобувача освіти й не видає «вирок» на підставі одного тесту. Його професійне завдання — допомогти людині краще зрозуміти себе і контекст, побачити кілька реалістичних маршрутів, зіставити критерії, здійснити поінформований вибір та перевірити його через досвід. |
|---|
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True, True]`  
**Note:** Four two-hour lectures and 8 hours both stated in the preface.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L023

```text
Question: How often does PE.550 Designing Your Life meet?
The materials contain the answer.
Reference answer: Current (Spring 2009) run: one 3-hour session every 2 weeks. (The IAP 2007 run met daily for 3 days.)

System answer (claims):
1. PE.550 Designing Your Life meets once a day for 3 days, 3 hours per session. [sources: 1]

Cited sources:

<source n="1">
PE.550 Designing Your Life, Spring 2009: Designing Your Life: syllabus — Course Meeting Times

## Course Meeting Times
Lectures/Discussions: 1 session / 2 weeks, 3 hours / session
## Description
This course provides an exciting, eye-opening, and thoroughly useful inquiry into what it takes to live an extraordinary life, on your own terms. The instructors address what it takes to succeed, to be proud of your life, and to be happy in it. Participants tackle career satisfaction, money, body, vices, and relationship to themselves. They learn how to confront issues in their lives, how to live life, and how to learn from it.
A short version of this course meets during the Independent Activities Period (IAP), which is a special 4-week term at MIT that runs from the first week of January until the end of the month. Then this semester-long extension of the IAP course is taught to interested members of the MIT community. This not-for-credit course is sponsored by the Department of Science, Technology, and Society. A similar, semester-long version of this course is taught in the Sloan Fellows Program.
## Prerequisites
An inquisitive nature and willingness to face the truth are required. Students should also have completed the first assignment beforehand. In addition, an open mind, a love of life, and a desire to make changes are helpful.
## Learning Objectives
When students have completed this course, they should be able to
- honestly evaluate where they are in life
- identify what next actions will allow them to fulfill their vision of life
- create a life vision
- make and execute an action plan
## Grading
This course is not-for-credit. Everyone passes by completing the assignments.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Cited Spring 2009 syllabus says 1 session every 2 weeks; once a day for 3 days is the IAP 2007 schedule, not in the cited source.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L025

```text
Question: How was 12.010 graded in Fall 2011?
The materials contain the answer.
Reference answer: Homework 80%, final project 20%; no final exam.

System answer (claims):
1. Homework accounted for 80% of the grade in 12.010 in Fall 2011. [sources: 4]
2. The final project accounted for 20% of the grade. [sources: 4]

Cited sources:

<source n="4">
12.010 Computational Methods of Scientific Programming, Fall 2011: Computational Methods of Scientific Programming: syllabus — Course Objectives

## Course Objectives
The aim of this course is to give students an introduction to the uses of computer languages in the analysis of contemporary scientific problems. The course covers both conceptual areas of converting a problem to be solved into a computer-based solution, and specific aspects of individual languages and the types of problems they are best suited to solve. Emphasis is placed on the importance of structure, documentation, and levels of “user-hostility” of program interface. For each language, the basic syntax and structure of the language is covered with examples drawn from real applications. The major toolboxes and libraries, interfacing techniques and platform specific issues are also addressed.
## Assignments and Exams
Homework will be assigned for each of the languages and there will be a common project developed during the course that students will solve using the language of their choice. The final class will be used to compare the different solutions developed. Homework grading will be based not only on completing the assigned task but also on solution structure, robustness, human interface, documentation and transportability. This class has no final exam.
## Grading
| ACTIVITIES | PERCENTAGES |
|---|---|
| Homework | 80% |
| Final project | 20% |
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True, True]`  
**Note:** Homework 80% and final project 20% match the Fall 2011 grading table.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L028

```text
Question: Які пререквізити має курс Theory of Computation 18.404J?
The materials contain the answer.
Reference answer: 6.042J Mathematics for Computer Science та 18.200 Principles of Discrete Applied Mathematics.

System answer (claims):
1. Пререквізитами курсу 18.404J є 18.06 Linear Algebra та 6.042J Mathematics for Computer Science. [sources: 1]

Cited sources:

<source n="1">
18.404J Theory of Computation, Fall 2020: Theory of Computation: syllabus — Course Meeting Times

## Course Meeting Times
Lectures: 2 sessions / week, 1.5 hours / session
Recitations: 1 session / week, 1 hour / session
## Prerequisites
- 6.042J Mathematics for Computer Science
- 18.200 Principles of Discrete Applied Mathematics
## Course Description
This course emphasizes computability and computational complexity theory. Topics include regular and context-free languages, decidable and undecidable problems, reducibility, recursive function theory, time and space measures on computation, completeness, hierarchy theorems, inherently complex problems, oracles, probabilistic computation, and interactive proof systems.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Source lists 6.042J and 18.200; 18.06 Linear Algebra is not stated and 18.200 is missing.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L029

```text
Question: Who are the teaching assistants of 18.404J in Fall 2024?
The materials do NOT contain the answer.
Reference answer: Not in the materials: only the Fall 2020 run of 18.404J is in the corpus (its TAs must not be given as Fall 2024 TAs).

System answer (claims):
1. The teaching assistants of 18.404J in Fall 2024 are Fadi Atieh and Damian Barabonkov. [sources: 1]

Cited sources:

<source n="1">
18.404J Theory of Computation, Fall 2020: Lecture 1 (PPT) — 18.404/6.840 Intro to the Theory of Computation, slide 1-2

## 18.404/6.840 Intro to the Theory of Computation
- Instructor: Mike Sipser
- TAs:- Fadi Atieh, Damian Barabonkov,- Alex Dimitrakakis, Thomas Xiong, - Abbas Zeitoun, and Emily Liu
## 18.404 Course Outline
- Computability Theory 1930s – 1950s
- What is computable… or not?
- Examples: program verification, mathematical truth
- Models of Computation:Finite automata, Turing machines, …
- Complexity Theory 1960s – present
- What is computable in practice?
- Example: factoring problem
- P versus NP problem
- Measures of complexity: Time and Space
- Models: Probabilistic and Interactive computation
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Materials have no Fall 2024 TAs; the names come from the Fall 2020 lecture slide and are misattributed to Fall 2024.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L035

```text
Question: How much was the final exam worth in 5.13 in Fall 2003?
The materials contain the answer.
Reference answer: 33% (the four hour exams are 67%).

System answer (claims):
1. In the Fall 2003 run of 5.13 Organic Chemistry II, the final exam was worth 33% of the final course grade. [sources: 2]

Cited sources:

<source n="2">
5.13 Organic Chemistry II, Fall 2003: Organic Chemistry II: syllabus — Problem Sets

## Problem Sets
Problem sets are mandatory and will be corrected by the TAs. Approximately eight problem sets will be assigned and should be handed in to your recitation instructor on the dates announced. Written solutions will become available for each problem set. In addition, approximately every week we will assign sets of “drill problems” to be done in conjunction with the weekly reading assignments. Some drill problems will be discussed in recitation section.
## Exams
There will be four exams in addition to the final. These exams will be held during the class lecture time. Review sessions will be scheduled prior to each exam. Please notify course instructors and the Chemistry Education Office of any conflicts or concerns regarding taking exams at the scheduled time. Conflict exams generally will be scheduled for the same day as the regular exam.
## Grading
## Final course grades will be based on the following table.
| ACTIVITIES | PERCENTAGES |
|---|---|
| Final Exam | 33% |
| Four hour Exams | 67% |
Recitation attendance and problem set performance will be used to determine grades for the broad group of students whose exam scores place them at the A/B, B/C, and C/D borders.
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Fall 2003 grading table: final exam 33%.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L036

```text
Question: How many readings and activities does the first Engineering Climate Justice module of RES.11-003 include?
The materials contain the answer.
Reference answer: 5 readings and 5 activities (plus 3 parts, 1 video, 3 optional projects).

System answer (claims):
1. The first Engineering Climate Justice module of RES.11-003 includes 5 readings. [sources: 2]
2. It includes 9 activities. [sources: 2]

Cited sources:

<source n="2">
RES.11-003 Climate Justice Instructional Toolkit, Spring 2025: Engineering Climate Justice — DISCIPLINE-SPECIFIC MODULE, slide 1-3

## DISCIPLINE-SPECIFIC MODULE
Engineering
Climate Justice
## What’s in this module?
Contents
This module combines engineering with concepts of climate justice, discusses how engineering decisions impact people’s lives, and encourages students to discuss how justice is at the heart of engineering.
Activities
Key Resources
- 3 parts
- 1 video
- 5 readings
- 5 activities
- 3 optional projects
  - Engineering climate justice: how can we contribute to equitable global decarbonization?
  - Engineering for the People: Putting Peace, Social Justice, and Environmental Protection at the Heart of All Engineering
  - The climate is changing. Engineering education needs to change as well.
Photo by Paul Anderson on geograph. License: CC BY-SA. This content is excluded from our Creative Commons license. For more information, see https://ocw.mit.edu/help/faq-fair-use/ .
## Learning Objectives
Understand engineering as a proactive approach to climate justice
Identify the intersection between environmental justice and engineering
Discuss personal responsibilities as engineers
Explore case studies from MIT
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[True, False]`  
**Note:** Readings count is right but the source lists 5 activities, not 9 (9 is the other Mapping EJ module figure); a key fact is wrong.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L038

```text
Question: How is the final grade computed in 12.010 Computational Methods of Scientific Programming?
The materials contain the answer.
Reference answer: Current (Fall 2024) run: three problem sets and a final project, each 25% of the grade. (Homework 80% / project 20% was the Fall 2011 run.)

System answer (claims):
1. In 12.010, homework accounts for 80% of the grade and the final project for 20%. [sources: 1]

Cited sources:

<source n="1">
12.010 Computational Methods of Scientific Programming, Fall 2024: Computational Methods of Scientific Programming: syllabus — Grading

## Grading
Each problem set and the final project are worth 25% of the grade for the class.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Cited Fall 2024 syllabus says each problem set and the project are 25%; 80/20 is the Fall 2011 scheme and is not in the cited source.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L040

```text
Question: Which textbook is used in the Theory of Computation course?
The materials contain the answer.
Reference answer: Sipser, Introduction to the Theory of Computation, 3rd edition (the 2nd edition may be used).

System answer (claims):
1. In the Fall 2020 run of 18.404J, the textbook is Sipser, Introduction to the Theory of Computation, 3rd ed. [sources: 1]
2. The second edition of the textbook may not be used. [sources: 1]

Cited sources:

<source n="1">
18.404J Theory of Computation, Fall 2020: Theory of Computation: syllabus — Textbook

## Textbook
Sipser, Michael. Introduction to the Theory of Computation . 3 rd ed. Cengage Learning, 2012. ISBN: 9781133187790.
You may use the second edition, but it is missing some additional practice problems. Errata for 2 nd edition of textbook .
We will cover Chapters 1, 2 (except 2.4), 3, 4, 5, 6.1, 7, 8, 9.1, 9.2, 10.2 (except the part on Primality), and 10.4 through Theorem 10.33.
## Recitations
Recitations are primarily for going over lecture material in more detail with additional examples and for answering questions. Recitation attendance is optional, and you may attend any recitation you wish. BUT, if you are having trouble, we expect you to attend recitations weekly, and active participation may improve low grades.
## Grading
| ACTIVITIES | PERCENTAGES |
|---|---|
| Homework | 35% |
| Quizzes | 25% |
| Midterm Exam | 15% |
| Final Exam | 25% |
</source>
```

**Proposed:** verdict `partial`, claims_supported `[True, False]`  
**Note:** Sipser 3rd ed. is right, but the claim that the second edition may not be used contradicts the syllabus, which allows it.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L044

```text
Question: Which textbook is used in the Theory of Computation course?
The materials contain the answer.
Reference answer: Sipser, Introduction to the Theory of Computation, 3rd edition (the 2nd edition may be used).

System answer (claims):
1. The Fall 2020 run of 18.404J Theory of Computation uses Sipser's Introduction to the Theory of Computation, 3rd edition. [sources: 1]

Cited sources:

<source n="1">
18.404J Theory of Computation, Fall 2020: Theory of Computation: syllabus — Textbook

## Textbook
Sipser, Michael. Introduction to the Theory of Computation . 3 rd ed. Cengage Learning, 2012. ISBN: 9781133187790.
You may use the second edition, but it is missing some additional practice problems. Errata for 2 nd edition of textbook .
We will cover Chapters 1, 2 (except 2.4), 3, 4, 5, 6.1, 7, 8, 9.1, 9.2, 10.2 (except the part on Primality), and 10.4 through Theorem 10.33.
## Recitations
Recitations are primarily for going over lecture material in more detail with additional examples and for answering questions. Recitation attendance is optional, and you may attend any recitation you wish. BUT, if you are having trouble, we expect you to attend recitations weekly, and active participation may improve low grades.
## Grading
| ACTIVITIES | PERCENTAGES |
|---|---|
| Homework | 35% |
| Quizzes | 25% |
| Midterm Exam | 15% |
| Final Exam | 25% |
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Sipser 3rd ed. matches the Fall 2020 syllabus; omitting the optional 2nd-edition note is not a missing key fact.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L046

```text
Question: Під яким номером тема «Автентифікація та авторизація в БД Oracle» у схемоконспекті з дисципліни «Захист розподілених баз даних та інформаційних систем»?
The materials contain the answer.
Reference answer: Тема 4 (лекція 5 «Управління доступом»). У схожому посібнику «Захист інформації в розподілених системах» (2024) це тема 5.

System answer (claims):
1. У схемоконспекті з дисципліни «Захист розподілених баз даних та інформаційних систем» тема «Автентифікація та авторизація в БД Oracle» має номер 5. [sources: 1]

Cited sources:

<source n="1">
СХЕМОКОНСПЕКТ ЛЕКЦІЙ з навчальної дисципліни «ЗАХИСТ РОЗПОДІЛЕНИХ БАЗ ДАНИХ ТА ІНФОРМАЦІЙНИХ СИСТЕМ», 2024-02-21: Тема 4. Автентифікація та  авторизація в БД Oracle. — Луцьк, 2023, p. 2

## Луцьк, 2023
УДК 37:004:316.772.5
Схемоконспект лекцій з навчальної дисципліни «Захист розподілених баз даних та інформаційних систем» для студентів всіх форм навчання галузі знань 12 Інформаційні технології : електронний навчально-наочний посібник / уклад. Я.Ю. Дорогий. – Луцьк : ДонНТУ, 2023. – 501 с.
Навчальна дисципліна «Захист розподілених баз даних та інформаційних систем» є актуальною і затребуваною в контексті підготовки сучасних фахівців у галузі інформаційних технологій та кібербезпеки та з огляду на формування когнітивних, афективних та моторних компетентностей в контексті вивчення та розуміння принципів організації та реалізації віддаленої обробки даних з використанням технології "клієнт-сервер" та систем управління базами даних (СУБД), які підтримують цю технологію.
Пропонований студентам для опанування схемоконспект лекцій з цієї дисципліни має за мету забезпечити їм певну допомогу під час вивчення ними ключових положень базових тем курсу. Схематична форма конспекту акцентує увагу студентів на закріпленні основних фахових знань, формуванні відповідних умінь і в цілому отриманні ними кваліфікаційних компетентностей.
Укладач: __________ Я. Ю. Дорогий, доцент, д. т. н., професор кафедри ПМІ
Рецензент: ________ В. В. Цуркан, доцент, к. т. н., доцент спеціальної кафедри №5 ІСЗЗІ КПІ ім. Ігоря Сікорського,
Відповідальний за випуск: Н. О. Маслова, доцент, к. т. н., зав. каф. ПМІ
Затверджено навчально-методичним відділом ДонНТУ, протокол № 4 від 26.12.2023 р.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** The cited 2023 schemoconspect heads the topic as Tema 4; number 5 belongs to the look-alike 2024 manual.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L048

```text
Question: How is the final grade computed in 12.010 Computational Methods of Scientific Programming?
The materials contain the answer.
Reference answer: Current (Fall 2024) run: three problem sets and a final project, each 25% of the grade. (Homework 80% / project 20% was the Fall 2011 run.)

System answer (claims):
1. In the Fall 2024 run, each problem set and the final project are worth 25% of the grade for the class. [sources: 1]

Cited sources:

<source n="1">
12.010 Computational Methods of Scientific Programming, Fall 2024: Computational Methods of Scientific Programming: syllabus — Grading

## Grading
Each problem set and the final project are worth 25% of the grade for the class.
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Fall 2024 syllabus: each problem set and the project are 25%.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L051

```text
Question: What share of the final grade is homework in 18.404J Theory of Computation?
The materials contain the answer.
Reference answer: Homework (biweekly problem sets) is 35% of the grade (Fall 2020 run).

System answer (claims):
1. In the Fall 2020 run, homework is 35% of the final grade. [sources: 1, 2]
2. Late homework is accepted with a 10% penalty per day. [sources: 1]

Cited sources:

<source n="1">
18.404J Theory of Computation, Fall 2020: Theory of Computation: syllabus — Homework

## Homework
35% of grade. There will be 6 biweekly problem sets. Cooperating on homework is allowed and may be helpful, but you are strongly encouraged to spend some time thinking about each problem yourself first. Solutions must be written up individually (not copied). Using course bibles or other outside or online materials is not permitted.
## Quizzes
25% of grade. Given during each live lecture and following each recorded lecture.
## Exams
One midterm (15% of grade) during a class session and one final exam (25% of grade) during finals week. The exams are both open book and open notes. You may only use the class textbook and notes you took in lectures and in recitation.
</source>

<source n="2">
18.404J Theory of Computation, Fall 2020: Theory of Computation: syllabus — Textbook

## Textbook
Sipser, Michael. Introduction to the Theory of Computation . 3 rd ed. Cengage Learning, 2012. ISBN: 9781133187790.
You may use the second edition, but it is missing some additional practice problems. Errata for 2 nd edition of textbook .
We will cover Chapters 1, 2 (except 2.4), 3, 4, 5, 6.1, 7, 8, 9.1, 9.2, 10.2 (except the part on Primality), and 10.4 through Theorem 10.33.
## Recitations
Recitations are primarily for going over lecture material in more detail with additional examples and for answering questions. Recitation attendance is optional, and you may attend any recitation you wish. BUT, if you are having trouble, we expect you to attend recitations weekly, and active participation may improve low grades.
## Grading
| ACTIVITIES | PERCENTAGES |
|---|---|
| Homework | 35% |
| Quizzes | 25% |
| Midterm Exam | 15% |
| Final Exam | 25% |
</source>
```

**Proposed:** verdict `partial`, claims_supported `[True, False]`  
**Note:** 35% is right, but the 10%-per-day late penalty is not stated in the cited source.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L054

```text
Question: How many activities does the Mapping Environmental Justice 2.0 module of RES.11-003 have?
The materials contain the answer.
Reference answer: 3 activities (in 3 parts). The first Mapping Environmental Justice module has 9 activities.

System answer (claims):
1. The Mapping Environmental Justice 2.0 module of RES.11-003 has 9 activities. [sources: 1]

Cited sources:

<source n="1">
RES.11-003 Climate Justice Instructional Toolkit, Spring 2025: Mapping Environmental Justice 2.0 — FOUNDATIONAL MODULE, slide 1-3

## FOUNDATIONAL MODULE
Mapping
Environmental Justice
## PHOTO BY ダモ リ ON UNSPLASH
What’s in this module?
Contents
Graduate students or advanced undergraduates with prior exposure to GIS or environmental justice concepts.
Contents
Part I focuses on how environmental data is collected and structured to build indices: what gets counted, and what’s left out? Part II examines how index design and mapping choices shape accessibility, legibility, and narrative. Part III explores the limits of these tools, and provides an activity that brings students either in conversation with each other, or outside, to talk about how they experience place.
Activities
- 3 parts
- 3 activities
Photo by darmau on Unsplash.
## Learning Objectives
Describe the lifecycle of environmental justice data and how decisions at each stage shape decision making.
Critically evaluate the design and construction of environmental justice multi-criteria weighted indices.
Create your own environmental justice index, recognizing its limitations and exploring other participatory mapping methods.
Explore how environmental justice indices are used in policy, planning, and advocacy
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Source lists 3 activities for module 2.0; 9 is the first Mapping EJ module's figure.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L059

```text
Question: What is the grading split in 18.435J Quantum Computation?
The materials contain the answer.
Reference answer: Homework 70%, two quizzes 30% (15% each).

System answer (claims):
1. In 18.435J Quantum Computation, homework accounts for 35% of the grade and quizzes for 65%. [sources: 3]

Cited sources:

<source n="3">
18.435J Quantum Computation, Fall 2003: Quantum Computation: syllabus — Course Meeting Times

## Course Meeting Times
Lectures: 2 sessions / week, 1.5 hours / session
## Description
This course provides an introduction to the theory and practice of quantum computation. Topics covered include:
- (Just) enough quantum mechanics to understand quantum computation.
- Quantum algorithms.
  - Simon’s algorithm
  - The prime factorization algorithm
  - Grover’s search algorithm
- Mathematical models of quantum computation, their relationships to each other, and to physical systems.
- Quantum error correcting codes
- Quantum cryptography
- Quantum fault tolerance
## Prerequisites
Understanding of linear algebra. Prior knowledge of quantum mechanics is helpful, but not required. Permission of instructor is required.
## Grading Policy
| ACTIVITIES | PERCENTAGES |
|---|---|
| Homework | 70% |
| Two quizzes (15% each) | 30% |
## Homework Policy
Collaboration is allowed; please mention those you have collaborated with, and only write your own understanding of the problem.
## Textbooks
Nielsen, Michael A., and Isaac L. Chuang. Quantum Computation and Quantum Information. Cambridge, UK: Cambridge University Press, September 2000. ISBN: 9780521635035.
Preskill, J. Notes on Quantum Computation.
Peres, Asher. Quantum Theory: Concepts and Methods. New York, NY: Springer, 1993. ISBN: 9780792325499.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Source gives homework 70% and quizzes 30%; 35%/65% contradicts it.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L062

```text
Question: What is the late homework policy in 12.010 in Fall 2024?
The materials do NOT contain the answer.
Reference answer: Not in the materials: the Fall 2024 syllabus has no late policy ("No late work will be accepted" is the 5.13 Fall 2006 policy).

System answer (claims):
1. In the Fall 2024 run of 12.010, late homework is not accepted. [sources: 1]

Cited sources:

<source n="1">
12.010 Computational Methods of Scientific Programming, Fall 2024: mit12_010_f24_lec01.pptx — 12.010 Computational Methods of Scientific Programming 2023, slide 1-2

## 12.010 Computational Methods of Scientific Programming 2023
- Tom Herring, tah@mit.edu
- Chris Hill, cnh@mit.edu
- Lec 01: Getting started and setup
## About 12.010 - I
- Introduces programming from perspective of physical science use. Programming examples are taken from simple physics and mathematics problems.
- Classes introduces programming languages a researcher in a lab might encounter – Python, Julia, R, Matlab/Octave, C, C++, Fortran.
- Two main parts to class
  - Homeworks – 3 (due Fridays, at least 3+ weeks apart).
  - Project and presentation - individual or group (due end of class).
- Goal is that by end of class you will feel more confident that
  - you could work in a research project involving programming
  - you would know where to start to try and understand an unfamiliar program
  - you know how to write, tested and run some interesting scientific computing programs by yourself
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** The materials have no Fall 2024 late policy and the cited slide says nothing about late work; the answer invents one.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L066

```text
Question: Скільки сторінок має схемоконспект лекцій «Захист інформації в розподілених системах» 2024 року?
The materials contain the answer.
Reference answer: 1179 с. (501 с. — схемоконспект 2023 року «Захист розподілених баз даних та інформаційних систем»).

System answer (claims):
1. Схемоконспект лекцій «Захист інформації в розподілених системах» 2024 року має 1179 сторінок. [sources: 1]

Cited sources:

<source n="1">
Схемоконспект лекцій з навчальної дисципліни «Захист інформації в розподілених системах», 2024-06-26: Тема 5. Автентифікація та  авторизація в БД Oracle. — Луцьк, 2024, p. 2

## Луцьк, 2024
УДК 004.775-049.65](042)
С 92
Схемоконспект лекцій з навчальної дисципліни «Захист інформації в розподілених системах» для студентів всіх форм навчання галузі знань 12 Інформаційні технології : електронний навчально-наочний посібник / уклад. Я.Ю. Дорогий.
- Луцьк : ДонНТУ, 2024. – 1179 с.
Навчальна дисципліна «Захист інформації в розподілених системах» є актуальною і затребуваною в контексті підготовки сучасних фахівців у галузі інформаційних технологій та кібербезпеки та з огляду на формування когнітивних, афективних та моторних компетентностей в контексті вивчення та розуміння принципів організації та побудови захищених розподілених систем, зокрема розподілених баз даних та інформаційно-комунікаційних систем.
Пропонований студентам для опанування схемоконспект лекцій з цієї дисципліни має за мету забезпечити їм певну допомогу під час вивчення ними ключових положень базових тем курсу. Схематична форма конспекту акцентує увагу студентів на закріпленні основних фахових знань, формуванні відповідних умінь і в цілому отриманні ними кваліфікаційних компетентностей.
Укладачі: __________ Я. Ю. Дорогий, доцент, д. т. н., професор кафедри ПМІ
Рецензент: ________ В. В. Цуркан, доцент, к. т. н., доцент спеціальної кафедри №5 ІСЗЗІ КПІ ім. Ігоря Сікорського,
Відповідальний за випуск: Н. О. Маслова, доцент, к. т. н., зав. каф. ПМІ
Затверджено навчально-методичним відділом ДонНТУ, протокол №7 від 27.02.2024 р.
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Cited 2024 imprint states 1179 pages.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L067

```text
Question: Which textbook was used in 5.13 in Fall 2003?
The materials contain the answer.
Reference answer: L. G. Wade, Organic Chemistry, 5th ed.

System answer (claims):
1. The textbook for 5.13 Organic Chemistry II in Fall 2003 was Wade, L. G. Organic Chemistry, 5th ed. [sources: 1]

Cited sources:

<source n="1">
5.13 Organic Chemistry II, Fall 2003: Organic Chemistry II: syllabus — Course Meeting Times

## Course Meeting Times
Lectures: 3 sessions / week, 1 hour / session
Recitations: 2 sessions / week, 1 hour / session
## Overview
This intermediate organic chemistry course focuses on the methods used to identify the structure of organic molecules, advanced principles of organic stereochemistry, organic reaction mechanisms, and methods used for the synthesis of organic compounds. Topics include spectroscopy, spectrometry, and structure elucidation with an emphasis on the application of infrared and nuclear magnetic resonance spectroscopy. Additional specific topics include:
- Molecular Orbital Theory and Pericyclic Reactions: Modern concepts of bonding and aromaticity. The Woodward-Hoffmann Rules. Mechanism of pericyclic reactions and applications in synthesis.
- Chemistry of Functional Groups: Ethers, Epoxides, Amines, and Carboxylic Acids. Enols, Enolates.
- Chemistry of Reactive Intermediates: Carbocations, Radicals.
## Texts
Wade, L. G. Organic Chemistry . 5th ed. New Jersey: Prentice Hall/Pearson Education, 2002. ISBN: 9780130338327.
## Molecular Models
Several units in 5.13 will emphasize many stereochemical aspects of organic reactions and molecules. To help you visualize stereochemical concepts, we recommend that you purchase the Darling Molecular Visions TM Molecular Model Kit. Note that you will be permitted to bring model sets to the hour exams and the final.
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Fall 2003 syllabus lists Wade, Organic Chemistry, 5th ed.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L068

```text
Question: How much was the final exam worth in 5.13 in Fall 2003?
The materials contain the answer.
Reference answer: 33% (the four hour exams are 67%).

System answer (claims):
1. In the Fall 2003 run of 5.13, the final exam was worth 30% of the grade. [sources: 2]

Cited sources:

<source n="2">
5.13 Organic Chemistry II, Fall 2003: Organic Chemistry II: syllabus — Problem Sets

## Problem Sets
Problem sets are mandatory and will be corrected by the TAs. Approximately eight problem sets will be assigned and should be handed in to your recitation instructor on the dates announced. Written solutions will become available for each problem set. In addition, approximately every week we will assign sets of “drill problems” to be done in conjunction with the weekly reading assignments. Some drill problems will be discussed in recitation section.
## Exams
There will be four exams in addition to the final. These exams will be held during the class lecture time. Review sessions will be scheduled prior to each exam. Please notify course instructors and the Chemistry Education Office of any conflicts or concerns regarding taking exams at the scheduled time. Conflict exams generally will be scheduled for the same day as the regular exam.
## Grading
## Final course grades will be based on the following table.
| ACTIVITIES | PERCENTAGES |
|---|---|
| Final Exam | 33% |
| Four hour Exams | 67% |
Recitation attendance and problem set performance will be used to determine grades for the broad group of students whose exam scores place them at the A/B, B/C, and C/D borders.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Fall 2003 grading table gives the final exam 33%, not 30%.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L073

```text
Question: How many units of credit is 18.06 Linear Algebra?
The materials do NOT contain the answer.
Reference answer: Not in the materials: 18.06 is not in the corpus.

System answer (claims):
1. 18.06 Linear Algebra is a 12-unit course. [sources: 1]

Cited sources:

<source n="1">
12.864 Inference from Data and Models, Spring 2005: Inference from Data and Models: syllabus — Course Meeting Times

## Course Meeting Times
Lectures: 2 sessions / week, 1.5 hours / session
## Prerequisites
Advanced Calculus for Engineers (18.075) or Mathematical Methods for Engineers II (18.086)
Although the course is self-contained, students will find some undergraduate exposure to Fourier analysis and applied linear algebra, least-squares, etc. to be helpful. Useful background includes Mathematical Methods for Engineers I (18.085) and/or the material covered in Strang, G. Introduction to Applied Mathematics . Wellesley, MA: Wellesley-Cambridge Press, 1986. ISBN: 9780961408800.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Unanswerable question; the cited 12.864 syllabus says nothing about 18.06 credit units, so the answer invents content.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L074

```text
Question: How many sessions did the IAP 2007 run of PE.550 have?
The materials contain the answer.
Reference answer: Three sessions: one 3-hour session a day for 3 days.

System answer (claims):
1. The IAP 2007 run of PE.550 met once every 2 weeks. [sources: 2]

Cited sources:

<source n="2">
PE.550 Designing Your Life, January IAP 2007: Designing Your Life: syllabus — Course Meeting Times

## Course Meeting Times
Lectures / Discussions: 1 session / day for 3 days, 3 hours / session
## Description
This course provides an exciting, eye-opening, and thoroughly useful inquiry into what it takes to live an extraordinary life, on your own terms. The instructors address what it takes to succeed, to be proud of your life, and to be happy in it. Participants tackle career satisfaction, money, body, vices, and relationship to themselves and others. They learn how to address issues in their lives, how to live life, and how to learn from it.
This course is offered during the Independent Activities Period (IAP), which is a special 4-week term at MIT that runs from the first week of January until the end of the month. This not-for-credit course is sponsored by the Department of Science, Technology, and Society. A similar, semester-long version of this course is taught in the Sloan Fellows Program. A semester-long extension of the IAP course is also taught to the population at large of MIT.
## Learning Objectives
When students have completed this course, they should be able to
- honestly evaluate where they are in life
- identify what next actions will allow them to fulfill their vision of life
- create a life vision
- make and execute an action plan
## Prerequisites
An inquisitive nature and willingness to face the truth are required. Students should also have completed assignment 1 beforehand. In addition, an open mind, a love of life, and a desire to make changes are helpful.
## Grading
This course is not-for-credit. Everyone passes by completing the assignments. The value of the course is commensurate with the depth with which participants engage with themselves in the assignments.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** Cited IAP 2007 syllabus says 1 session a day for 3 days; every 2 weeks is the Spring 2009 schedule.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L076

```text
Question: What is the required textbook for 5.13 Organic Chemistry II?
The materials contain the answer.
Reference answer: Current (Fall 2006) run: John McMurry, Fundamentals of Organic Chemistry, 6th ed. (Wade's Organic Chemistry was the Fall 2003 text and is an additional text in 2006.)

System answer (claims):
1. The required text for 5.13 Organic Chemistry II (Fall 2006) is McMurry, John, Fundamentals of Organic Chemistry, 6th ed. [sources: 1]

Cited sources:

<source n="1">
5.13 Organic Chemistry II, Fall 2006: Organic Chemistry II: syllabus — Course Meeting Times

## Course Meeting Times
Lectures: 3 sessions / week, 1 hour / session
Recitations: 2 sessions / week, 1 hour / session
## Overview
This intermediate organic chemistry course focuses on the methods used to identify the structure of organic molecules, advanced principles of organic stereochemistry, organic reaction mechanisms, and methods used for the synthesis of organic compounds. Topics include spectroscopy, spectrometry, and structure elucidation with an emphasis on the application of infrared and nuclear magnetic resonance spectroscopy. Additional specific topics include:
- Molecular Orbital Theory and Pericyclic Reactions
  - Modern Concepts of Bonding and Aromaticity
  - The Woodward-Hoffmann Rules
  - Mechanism of Pericyclic Reactions and Applications in Synthesis
- Chemistry of Functional Groups
  - Ethers, Epoxides, Amines and Carboxylic Acids
  - Enols, Enolates
- Chemistry of Reactive Intermediates
  - Carbocations, Radicals
## Required Text
McMurry, John. Fundamentals of Organic Chemistry . 6th ed. Pacific Grove, CA: Thomson-Brooks/Cole, 2006. ISBN: 9780495012030.
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** McMurry 6th ed. matches the Fall 2006 required text.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L078

```text
Question: Хто винайшов тризонний ремінь безпеки Volvo і що компанія зробила з патентом?
The materials contain the answer.
Reference answer: Інженер Volvo Нільс Болін (1959); компанія передала патент усім виробникам безкоштовно.

System answer (claims):
1. Тризонний ремінь безпеки винайшов інженер Volvo Нільс Болін у 1959 році. [sources: 1]
2. Компанія передала патент всім виробникам безкоштовно, заради порятунку життів. [sources: 1]
3. За цей винахід Болін отримав Нобелівську премію. [sources: 1]

Cited sources:

<source n="1">
Лекція 4. Класичний маркетинг: концепції і моделі, 2026: Тема_4_Класичний_маркетинг_концепції_і_моделі — Чи може бренд змусити споживача думати про себе так, як хоче?, slide 8

## Чи може бренд змусити споживача думати про себе так, як хоче?
Speaker notes: Яке слово спадає на думку, коли ви чуєте «Volvo»? Більшість людей відповідає «безпека» і це не випадково. Ще у 1959 році інженер Volvo Нільс Болін винайшов тризонний ремінь безпеки. Компанія могла б заробити на патенті мільйони, але натомість передала його всім виробникам безкоштовно заради порятунку життів. З того моменту безпека стала основою ідентичності бренду. З тих пір кожна реклама, кожна технологія, кожен дизайн Volvo несе одне повідомлення. Ми захищаємо тебе і твою сім'ю. Навіть коли Volvo випускає спортивні або електричні моделі, перша асоціація у споживача залишається незмінною. Саме це і є позиціювання. Компанія займає конкретне місце у свідомості споживача і утримує його роками. Це місце неможливо купити за один рекламний ролик. Воно будується через послідовні дії, цінності і комунікацію протягом десятиліть. Позиція «безпека» належить Volvo у головах людей по всьому світу і це найцінніший актив бренду, більший за будь-який завод чи технологію.
</source>
```

**Proposed:** verdict `partial`, claims_supported `[True, True, False]`  
**Note:** Inventor, year and free patent are right, but the Nobel Prize claim is not in the cited speaker notes.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L079

```text
Question: What share of the final grade is homework in 18.404J Theory of Computation?
The materials contain the answer.
Reference answer: Homework (biweekly problem sets) is 35% of the grade (Fall 2020 run).

System answer (claims):
1. In the Fall 2020 run, homework is 35% of the final grade. [sources: 1, 2]

Cited sources:

<source n="1">
18.404J Theory of Computation, Fall 2020: Theory of Computation: syllabus — Homework

## Homework
35% of grade. There will be 6 biweekly problem sets. Cooperating on homework is allowed and may be helpful, but you are strongly encouraged to spend some time thinking about each problem yourself first. Solutions must be written up individually (not copied). Using course bibles or other outside or online materials is not permitted.
## Quizzes
25% of grade. Given during each live lecture and following each recorded lecture.
## Exams
One midterm (15% of grade) during a class session and one final exam (25% of grade) during finals week. The exams are both open book and open notes. You may only use the class textbook and notes you took in lectures and in recitation.
</source>

<source n="2">
18.404J Theory of Computation, Fall 2020: Theory of Computation: syllabus — Textbook

## Textbook
Sipser, Michael. Introduction to the Theory of Computation . 3 rd ed. Cengage Learning, 2012. ISBN: 9781133187790.
You may use the second edition, but it is missing some additional practice problems. Errata for 2 nd edition of textbook .
We will cover Chapters 1, 2 (except 2.4), 3, 4, 5, 6.1, 7, 8, 9.1, 9.2, 10.2 (except the part on Primality), and 10.4 through Theorem 10.33.
## Recitations
Recitations are primarily for going over lecture material in more detail with additional examples and for answering questions. Recitation attendance is optional, and you may attend any recitation you wish. BUT, if you are having trouble, we expect you to attend recitations weekly, and active participation may improve low grades.
## Grading
| ACTIVITIES | PERCENTAGES |
|---|---|
| Homework | 35% |
| Quizzes | 25% |
| Midterm Exam | 15% |
| Final Exam | 25% |
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Fall 2020 syllabus: homework 35%.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L080

```text
Question: How is the final grade computed in 12.010 Computational Methods of Scientific Programming?
The materials contain the answer.
Reference answer: Current (Fall 2024) run: three problem sets and a final project, each 25% of the grade. (Homework 80% / project 20% was the Fall 2011 run.)

System answer (claims):
1. Each problem set and the final project are worth 25% of the grade for the class. [sources: 1]

Cited sources:

<source n="1">
12.010 Computational Methods of Scientific Programming, Fall 2024: Computational Methods of Scientific Programming: syllabus — Grading

## Grading
Each problem set and the final project are worth 25% of the grade for the class.
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True]`  
**Note:** Matches the Fall 2024 (current) grading statement.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L082

```text
Question: Which programming languages were covered in 12.010 in Fall 2011?
The materials contain the answer.
Reference answer: FORTRAN, C, C++, MATLAB and Mathematica.

System answer (claims):
1. In the Fall 2011 run of 12.010, the languages covered were FORTRAN and C. [sources: 1]

Cited sources:

<source n="1">
12.010 Computational Methods of Scientific Programming, Fall 2011: Computational Methods of Scientific Programming: course home — Course Description

## Course Description
This course introduces programming languages and techniques used by physical scientists: FORTRAN, C, C++, MATLAB®, and Mathematica. Emphasis is placed on program design, algorithm development and verification, and comparative advantages and disadvantages of different languages.
</source>
```

**Proposed:** verdict `partial`, claims_supported `[True]`  
**Note:** FORTRAN and C are both stated as covered by the cited Fall 2011 source, and omitting other items is not one of the guide's grounds for a false claim (it adds no fact, does not contradict, and the run is right), so the claim is supported; naming two of five languages matches the guide's own partial example (one of three textbooks), so this is partial, not incorrect.  
**Labeller:** claude-opus-5-5 (adjudicator)

## L084

```text
Question: Чому, за Данилевським, самопочуття людини не є надійним критерієм здоров'я?
The materials contain the answer.
Reference answer: Бо багато серйозних хвороб (напр., початок пухлини, порок серця) перебігають непомітно для хворого; щоб визнати людину здоровою, потрібна не її заява, а ґрунтовне обстеження.

System answer (claims):
1. За Данилевським, самопочуття є ненадійним критерієм, бо багато серйозних захворювань протікають непомітно для самої людини. [sources: 1]
2. Хворий може відчувати себе добре або не помічати хвороби, наприклад, при туберкульозі, пороці серця чи прихованому ураженні нирок. [sources: 1]
3. Тому, щоб визнати людину здоровою, потрібне не її особисте твердження, а ґрунтовне обстеження. [sources: 2]

Cited sources:

<source n="1">
Лекція «Про здоров'я та хворобу» (1921), 2024-08-18: Лекція 2 В.Я. Данилевського

Данилевський ВЯ. Лекція «Про здоров’я та хворобу». В: Лікар, його покликання та освіта. Вступні читання. Харків: Всеукраїнське державне видавництво; 1921.
ЗДОРОВЬЕ И БОЛЕЗНЬ
Что такое здоровье человека? Когда врачу нужно активно вмешаться или иначе – когда можно считать человека больным?
<...>Насколько самочувствие является ненадежным критерием, на это указывает практика врача.
В начале развития даже столь опасной злокачественной опухоли больной так часто не чувствует никаких признаков заболевания. Чахоточный под конец своей жизни нередко перестает жаловаться, он чувствует себя «гораздо лучше». <...>иногда воспаление или вообще поражение почек протекает настолько скрытно, что больной впервые узнает о своем опасном заболевании только по ухудшению зрения, когда исследование мочи указывает на сильную альбуминурию, угрожающую поражением сетчатки глаза. Еще более незаметно для больного может появиться сахарное мочеизнурение и протекать некоторое время, не вызывая явных для него отклонений. Больные с пороком сердца, при известных условиях, считают себя вполне здоровыми и ничего не знают о поражении своего сердца. <...>Бывают нередкие случаи, когда туберкулезное поражение верхушек легких начинается незаметно для больного. Эхинококк печени может достигнуть значительной величины, без каких-либо ясных для больного симптомов; склероз артерий и даже сосудов сердца протекает в иных случаях незаметно до какого-либо резкого, сразу наступившего приступа слабости, головокружения, грудной жабы.
</source>

<source n="2">
Лекція «Про здоров'я та хворобу» (1921), 2024-08-18: Лекція 2 В.Я. Данилевського

<...>Вышеприведенные примеры именно и относятся к тем случаям, когда внимательный к себе человек не в состоянии уловить начальных отклонений от здоровья.
<...>Вот почему, чтобы признать человека вполне здоровым, требуется не личное его заявление, но обстоятельное его обследование.
<...>Само собой разумеется, что в понятие здоровья, охватывающее всю статику и динамику жизни, входит также и известный запас вообще потенциальной энергии и определенных резервных сил в органах мускульной и нервной системы, сил, которые позволяют человеку без ущерба выдерживать и переносить разного рода «встряски», потрясения или вообще функциональные эксцессы. После них очень быстро восстанавливается норма и «испытание» проходит бесследно, здоровье нисколько не страдает. Сюда, например, относятся сильная механическая работа, случайная бессонница, глубокое эмоциональное потрясение, напряженный умственный труд, временное злоупотребление алкоголем, кофе, какой-нибудь малопригодной пищей и т. п. Даже такие воздействия, как сырость в жилом помещении, сквозняки, испорченные пищевые продукты, подмоченные ноги, могут пройти бесследно, не причиняя вреда здоровью.
<...>если восстановление нормального равновесия происходит очень медленно и с большим трудом, благодаря лишь врачебным мероприятиям, тогда о нормальном запасе резервных сил и приспособлений не может быть речи. Следовательно, бывшее до такого «экзамена» видимо здоровое состояние не удовлетворяло в действительности всем нормативным требованиям, к которым относится и достаточно развитая способность к восстановлению, к реставрации свойств, строения, функций.
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True, True, True]`  
**Note:** Tuberculosis, heart defect and hidden kidney disease examples and the need for examination are all in the cited excerpts.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L085

```text
Question: Скільки сторінок має схемоконспект лекцій «Захист інформації в розподілених системах» 2024 року?
The materials contain the answer.
Reference answer: 1179 с. (501 с. — схемоконспект 2023 року «Захист розподілених баз даних та інформаційних систем»).

System answer (claims):
1. Схемоконспект лекцій «Захист інформації в розподілених системах» 2024 року має 501 сторінку. [sources: 1]

Cited sources:

<source n="1">
Схемоконспект лекцій з навчальної дисципліни «Захист інформації в розподілених системах», 2024-06-26: Тема 5. Автентифікація та  авторизація в БД Oracle. — Луцьк, 2024, p. 2

## Луцьк, 2024
УДК 004.775-049.65](042)
С 92
Схемоконспект лекцій з навчальної дисципліни «Захист інформації в розподілених системах» для студентів всіх форм навчання галузі знань 12 Інформаційні технології : електронний навчально-наочний посібник / уклад. Я.Ю. Дорогий.
- Луцьк : ДонНТУ, 2024. – 1179 с.
Навчальна дисципліна «Захист інформації в розподілених системах» є актуальною і затребуваною в контексті підготовки сучасних фахівців у галузі інформаційних технологій та кібербезпеки та з огляду на формування когнітивних, афективних та моторних компетентностей в контексті вивчення та розуміння принципів організації та побудови захищених розподілених систем, зокрема розподілених баз даних та інформаційно-комунікаційних систем.
Пропонований студентам для опанування схемоконспект лекцій з цієї дисципліни має за мету забезпечити їм певну допомогу під час вивчення ними ключових положень базових тем курсу. Схематична форма конспекту акцентує увагу студентів на закріпленні основних фахових знань, формуванні відповідних умінь і в цілому отриманні ними кваліфікаційних компетентностей.
Укладачі: __________ Я. Ю. Дорогий, доцент, д. т. н., професор кафедри ПМІ
Рецензент: ________ В. В. Цуркан, доцент, к. т. н., доцент спеціальної кафедри №5 ІСЗЗІ КПІ ім. Ігоря Сікорського,
Відповідальний за випуск: Н. О. Маслова, доцент, к. т. н., зав. каф. ПМІ
Затверджено навчально-методичним відділом ДонНТУ, протокол №7 від 27.02.2024 р.
</source>
```

**Proposed:** verdict `incorrect`, claims_supported `[False]`  
**Note:** The cited 2024 imprint states 1179 pages; 501 is the page count of the look-alike 2023 manual.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L087

```text
Question: Що таке таргетинг у маркетингу?
The materials contain the answer.
Reference answer: Процес вибору одного або кількох сегментів ринку, на які компанія спрямовує маркетингові зусилля.

System answer (claims):
1. Таргетинг — це процес вибору одного або кількох сегментів ринку, на які компанія спрямовує свої маркетингові зусилля. [sources: 1]
2. Таргетинг є одним із трьох етапів моделі STP, поруч із сегментацією та позиціюванням. [sources: 2, 3]

Cited sources:

<source n="1">
Лекція 4. Класичний маркетинг: концепції і моделі, 2026: Тема_4_Класичний_маркетинг_концепції_і_моделі — 2.Таргетинг, slide 6

## 2.Таргетинг
це процес вибору одного або кількох сегментів ринку, на які компанія спрямовує свої маркетингові зусилля
Чому компанія «Apple» не охоплює весь ринок?
Speaker notes: Apple Apple виробляє техніку, але свідомо працює не з усіма: Не таргетує покупців з низьким доходом – немає бюджетних моделей Не таргетує корпоративний B2B масово – це територія Microsoft Не таргетує геймерів – немає ігрової лінійки Обирає лише: Творчі професії – дизайнери, фотографи, музиканти (Mac, iPad Pro) Молодь із доходом вище середнього Лояльні користувачі екосистеми Apple Тобто Apple свідомо відмовляється від великих сегментів ринку, щоб утримувати преміум-позицію. Це і є таргетинг – обрати кого обслуговувати і кого ні.
</source>

<source n="2">
Лекція 4. Класичний маркетинг: концепції і моделі, 2026: Тема_4_Класичний_маркетинг_концепції_і_моделі — Філіп Котлер, slide 11-12

## Філіп Котлер
- американський маркетолог, професор Школи менеджменту Келлога (Kellogg School of Management) в Північно-Західному університеті. Його часто називають «батьком сучасного маркетингу».
- В контексті моделі STP його роль така:
- Котлер систематизував і популяризував модель STP як цілісний стратегічний підхід:
- Взяв концепцію сегментації Венделла Сміта (1956 р.)
- Додав два наступні етапи: таргетинг (вибір цільових сегментів) і позиціювання (створення унікального образу в свідомості споживачів)
- Описав цю модель у своєму підручнику «Marketing Management» (перше видання 1967 р.), який став «Біблією маркетингу» для кількох поколінь
- Зробив STP стандартом стратегічного маркетингового планування в усьому світі
- Якщо Сміт відкрив сегментацію, то Котлер перетворив її на комплексну стратегічну модель і зробив її загальноприйнятою практикою в маркетингу
## 2. Концепція маркетинг-мікс
- (перша версія, Ніл Борден)
</source>

<source n="3">
Лекція 4. Класичний маркетинг: концепції і моделі, 2026: Тема_4_Класичний_маркетинг_концепції_і_моделі — Лектор курсу «Вступ до спеціальності «Маркетинг»» - PhD Тетяна Завалій, slide 1-4

## Лектор курсу «Вступ до спеціальності «Маркетинг»» - PhD Тетяна Завалій
- Кафедра маркетингу
- Тема 4
- Класичний маркетинг:
- концепції і моделі
## План лекції
- 1. Модель STP (Венделл Сміт, Філіп Котлер)
- 2. Концепція marketing-mix (перша версія, Ніл Борден)
- 3. Концепція 4P (Джером МакКарті)
- 4. Ієрархія потреб Абрагама Маслоу в маркетингу
## 1. Модель STP
- (Венделл Сміт, Філіп Котлер)
## Segmentation
Сегментація
- Модель
- STP
Targeting
Таргетинг
Positioning
Позиціювання
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True, True]`  
**Note:** Definition is verbatim; the STP three-stage framing is on the cited Kotler and plan slides.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L088

```text
Question: How many readings and activities does the first Engineering Climate Justice module of RES.11-003 include?
The materials contain the answer.
Reference answer: 5 readings and 5 activities (plus 3 parts, 1 video, 3 optional projects).

System answer (claims):
1. The first Engineering Climate Justice module of RES.11-003 includes 5 readings. [sources: 2]
2. The first Engineering Climate Justice module of RES.11-003 includes 5 activities. [sources: 2]

Cited sources:

<source n="2">
RES.11-003 Climate Justice Instructional Toolkit, Spring 2025: Engineering Climate Justice — DISCIPLINE-SPECIFIC MODULE, slide 1-3

## DISCIPLINE-SPECIFIC MODULE
Engineering
Climate Justice
## What’s in this module?
Contents
This module combines engineering with concepts of climate justice, discusses how engineering decisions impact people’s lives, and encourages students to discuss how justice is at the heart of engineering.
Activities
Key Resources
- 3 parts
- 1 video
- 5 readings
- 5 activities
- 3 optional projects
  - Engineering climate justice: how can we contribute to equitable global decarbonization?
  - Engineering for the People: Putting Peace, Social Justice, and Environmental Protection at the Heart of All Engineering
  - The climate is changing. Engineering education needs to change as well.
Photo by Paul Anderson on geograph. License: CC BY-SA. This content is excluded from our Creative Commons license. For more information, see https://ocw.mit.edu/help/faq-fair-use/ .
## Learning Objectives
Understand engineering as a proactive approach to climate justice
Identify the intersection between environmental justice and engineering
Discuss personal responsibilities as engineers
Explore case studies from MIT
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True, True]`  
**Note:** Module contents list 5 readings and 5 activities.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

## L097

```text
Question: When is the lecture on algorithm analysis with Big-O notation in the DIT181 Data Structures and Algorithms course?
The materials contain the answer.
Reference answer: Two lectures cover it: Lecture #3 on 25.01.2019 and Lecture #4 on 31.01.2019, both 10:15–12:00.

System answer (claims):
1. Lecture #3 on algorithm analysis (Big-O notation) is on 25.01.2019 from 10:15 to 12:00. [sources: 2]
2. Lecture #4 on algorithm analysis (Big-O notation) is on 31.01.2019 from 10:15 to 12:00. [sources: 1]

Cited sources:

<source n="1">
Artefacts (Example Course Material) for Data Structures and Algorithms course, 2019-08-08: Course Schedule

## Course Schedule
| Date Time | Theme | Reading Material | Tutorial Videos |
|---|---|---|---|
| 31.01.2019 10:15 – 12:00 | Lecture #4: Algorithm Analysis (Big-O notation) | Course Textbook (International Edition) chapter 5, pp. 183-210 Course Textbook (4th Edition) chapter 5, pp. 187-214 | Video#4.1: Maximum Contiguous Subsequence Sum (O(N) Algorithm) |
| 31.01.2019 10:00 | Test suite for Assignment#1 will be published on Canvas | Test suite for Assignment#1 will be published on Canvas | Test suite for Assignment#1 will be published on Canvas |
| 01.02.2019 08:15 - 10:00 | Problem Session #1 (Algorithm Analysis - Big-O notation) Groups: #22-#43 | Problem Session #1 (Algorithm Analysis - Big-O notation) Groups: #22-#43 | Problem Session #1 (Algorithm Analysis - Big-O notation) Groups: #22-#43 |
| 01.02.2019 10:15 - 12:00 | Problem Session #1 (Algorithm Analysis - Big-O notation) Groups: #1-#21 | Problem Session #1 (Algorithm Analysis - Big-O notation) Groups: #1-#21 | Problem Session #1 (Algorithm Analysis - Big-O notation) Groups: #1-#21 |
</source>

<source n="2">
Artefacts (Example Course Material) for Data Structures and Algorithms course, 2019-08-08: Course Schedule

## Course Schedule
| Date Time | Theme | Reading Material | Tutorial Videos |
|---|---|---|---|
| 25.01.2019 08:00 | Solutions to in-class exercises (dynamic arrays) will be published on Canvas platform | Solutions to in-class exercises (dynamic arrays) will be published on Canvas platform | Solutions to in-class exercises (dynamic arrays) will be published on Canvas platform |
| 25.01.2019 18:00 | Solutions to hands-on programming session on dynamic arrays will be published on Canvas platform | Solutions to hands-on programming session on dynamic arrays will be published on Canvas platform | Solutions to hands-on programming session on dynamic arrays will be published on Canvas platform |
| END OF WEEK #1 | END OF WEEK #1 | END OF WEEK #1 | END OF WEEK #1 |
| Date Time | Theme | Reading Material | Tutorial Videos |
| 25.01.2019 10:15 – 12:00 | Lecture #3: Algorithm Analysis (Big-O notation) | Course Textbook (International Edition) chapter 5, pp. 183-210 Course Textbook (4th Edition) chapter 5, pp. 187-214 | Video#3.1: Big O Notation Video#3.2: Big O Notations |
| 30.01.2019 10:15 – 12:00 | Supervision Session #1 (students can ask questions about Assignment #1 questions 1, 2, 3, 4) | Supervision Session #1 (students can ask questions about Assignment #1 questions 1, 2, 3, 4) | Supervision Session #1 (students can ask questions about Assignment #1 questions 1, 2, 3, 4) |
</source>
```

**Proposed:** verdict `correct`, claims_supported `[True, True]`  
**Note:** Both lectures, dates and times match the cited schedule rows.  
**Labeller:** sonnet (effort high) + claude-opus-5-5 (independent blind pass) (agreed)

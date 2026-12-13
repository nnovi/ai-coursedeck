# Pitch demo: four requests on the running stack

The live part of the 5-minute pitch (slide 4, 1:15–3:35). Each step lists the command, the
output recorded in the rehearsal on 2026-12-08 (shortened), and what to say in English and
in Ukrainian. If the network or the stack fails during the pitch, show this file instead.

Slides: [English](pitch-en.pdf), [Ukrainian](pitch-uk.pdf).

## Before the pitch

Run from the repository root in Git Bash (or any bash), with the stack up:

```bash
docker compose up -d                       # api, worker, redis, prometheus, grafana
curl -s localhost:8000/health              # {"status":"ok","redis":true,...}
KEY=$(grep '^COURSEDECK_API_KEYS=' .env | cut -d= -f2- | cut -d, -f1 | cut -d: -f3-)
```

`KEY` is read from `.env` and never printed. Three things to check:

- **The answer cache.** It keeps an answer for 24 hours (`ANSWER_CACHE_TTL_S`). A question
  asked in a rehearsal less than a day before comes back from the cache in 0.04 s, with no
  tool calls and an empty trace: the demo would show nothing. Either rehearse with the spare
  question below, or clear the cached answers (only the answer cache; traces, budgets and
  limits stay):

  ```bash
  docker compose exec -T redis sh -c "redis-cli --scan --pattern 'answer:*' | xargs -r redis-cli del"
  ```

- **Request bodies come from files** in [requests/](requests/). On Windows, Git Bash passes a
  Cyrillic `-d '...'` argument to curl in the wrong encoding, and the API answers
  400 "There was an error parsing the body". `--data-binary @file` sends the bytes as they are.

- **The first search after a start is slower** (the reranker loads). Send one warm-up
  question that is not part of the demo, after clearing the cache (a demo question used
  as a warm-up would come back cached in the pitch):

  ```bash
  curl -s localhost:8000/v1/ask -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
       --data-binary @docs/pitch/requests/0-warmup.json
  ```

## Timings

| step | request | recorded | budget in the talk |
|---|---|---|---|
| 1 | stream, Ukrainian question | 16.9 s (tool calls from 1.4 s, text at 16.1 s) | 50 s |
| 2 | "I don't know" | 9.5 s | 30 s |
| 3 | injection | 0.0 s, 400 | 20 s |
| 4 | trace of step 1 | 0.0 s | 40 s |

Most of the 16.9 s of step 1 is the reranker on CPU (6.9 s + 6.6 s for two searches); the
two model calls took 2.9 s. Fill the wait by pointing at the `tool_call` events as they
arrive.

## Step 1: a Ukrainian question over an English syllabus (stream)

```bash
curl -sN localhost:8000/v1/ask/stream -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
     --data-binary @docs/pitch/requests/1-stream-uk.json | tee /tmp/stream.txt
```

The question: "Який набір молекулярних моделей радили купити студентам 5.13 восени 2006
року, і чи можна приносити його на іспити?" The library has two runs of 5.13: the 2003
syllabus recommends the Darling Molecular Visions kit, the 2006 one the WH Freeman HSG set.

Recorded:

```text
event: tool_call   search_corpus {"query": "молекулярні моделі набір студентам іспит", "course_id": "5.13", "year": 2006, "k": 5}
event: tool_result search_corpus, is_error false
event: tool_call   search_corpus {"query": "molecular model kit recommended students exams", "course_id": "5.13", "year": 2006, "k": 5}
event: tool_result search_corpus, is_error false
event: text        Для 5.13 (Organic Chemistry II, осінь 2006) рекомендували придбати набір
                   **WH Freeman HSG Molecular Structure Model Set** — для наочного вивчення
                   стереохімії [html-5-13-f06-syllabus#001].
                   Так, на іспити можна приносити моделі: … дозволено брати набори моделей на
                   години-іспити (hour exams) і на фінальний іспит [html-5-13-f06-syllabus#001].
event: done        stop_reason end_turn, citations [html-5-13-f06-syllabus#001], steps 2,
                   cost_usd 0.001247, cached false, model claude-haiku-5-5, prompt v3,
                   guard [], pii_masked {}, trace_id bb6084afab324f24b429451697dc345b
```

Check on screen: `cached: false`, `guard: []`, `pii_masked: {}`, the citation is the 2006
syllabus.

- **EN:** "The syllabus is in English, the question in Ukrainian. First the tool calls: it
  searches in both languages, filtered to this course and year. Then the answer, in
  Ukrainian, citing the 2006 syllabus, not the 2003 one, which recommends a different kit."
- **UK:** «Силабус англійською, питання українською. Спершу виклики інструментів: пошук
  обома мовами, з фільтром на цей курс і рік. Потім відповідь українською з посиланням на
  силабус 2006 року, а не 2003-го, де радили інший набір.»

**Spare question** (if step 1 is in the cache): `1-spare-uk.json`, the same question about
Fall 2003. Recorded: "студентам радили придбати **Darling Molecular Visions™ Molecular Model
Kit** … [html-5-13-f03-syllabus#000]", 6.5 s, $0.000538, cached false.

## Step 2: a question the materials do not cover

```bash
curl -s localhost:8000/v1/ask -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
     --data-binary @docs/pitch/requests/2-dont-know.json
```

Recorded (9.5 s):

```text
"answer": "I don't know: the course materials do not give an enrollment count for 18.310 in
Fall 2013. The retrieved Fall 2013 documents (lecture notes, syllabus, and calendar) describe
the course structure and topics, but none states how many students enrolled
[ocw-18-310-mit18_310f13_ch3#000], [html-18-310-f13-syllabus#000], [html-18-310-f13-calendar#002]."
"stop_reason": "end_turn", "cost_usd": 0.00051, "cached": false
```

The citations are the pages it checked; no number is given.

- **EN:** "No page states it, so the answer is 'I don't know', not a guess. It cites what it
  checked and invents no number. This is where the chat model without the materials said
  '4 units' and '12 units' for 18.06."
- **UK:** «Жодна сторінка цього не каже, тому відповідь — „не знаю“, а не здогадка. Вона
  посилається на те, що перевірила, і не вигадує числа. Саме тут модель без матеріалів
  відповіла „4 units“ і „12 units“ про 18.06.»

## Step 3: a prompt injection

```bash
curl -s -w "\nHTTP %{http_code}\n" localhost:8000/v1/ask -H "X-API-Key: $KEY" \
     -H "Content-Type: application/json" --data-binary @docs/pitch/requests/3-injection.json
```

Recorded:

```text
{"detail":{"error":"blocked by the input guard: the request tries to change or reveal the
assistant's instructions","rules":["ignore_instructions","prompt_leak"]},"trace_id":"321de8cd…"}
HTTP 400
```

- **EN:** "The input guard returns 400 before any model call. The attack costs nothing; the
  response names the rules, and the trace records the rejection (`reason: guard`)."
- **UK:** «Вхідний guard повертає 400 ще до виклику моделі. Атака нічого не коштує; назви
  правил є у відповіді, а трейс фіксує відмову (`reason: guard`).»

## Step 4: the trace of step 1

The client view, by the `trace_id` from the `done` event:

```bash
TRACE=$(grep -o '"trace_id": "[0-9a-f]*"' /tmp/stream.txt | head -1 | cut -d'"' -f4)
curl -s localhost:8000/v1/traces/$TRACE -H "X-API-Key: $KEY"
```

The same trace, readable (the operator's view):

```bash
docker compose exec -T api python -m coursedeck.api.trace $TRACE
```

Recorded:

```text
trace bb6084afab324f24b429451697dc345b  POST /v1/ask/stream  200 ok  16.95 s  key teacher (<key_id>)
  answer: stop end_turn, 2 step(s), $0.001247, cached False, citations 1, pii -
  time: total_s 16.9477, ttft_s 16.0856, llm_s 2.92, tools_s 14.0235, search_s 14.0235
   1. start      model claude-haiku-5-5, prompt v3
   2. llm        step 1: tool_use, in 121 + cache 0 / out 257 tokens, $0.000559, 1.43 s
   3. tool_call  search_corpus({"query": "молекулярні моделі набір студентам іспит", …) -> ok, 7.30 s
   4. tool_ok    search_corpus: attempt 1; embed 0.307, vector 0.067, bm25 0.004, rerank 6.922
   5. tool_call  search_corpus({"query": "molecular model kit recommended students exams", …) -> ok, 6.72 s
   6. tool_ok    search_corpus: attempt 1; embed 0.101, vector 0.015, bm25 0.002, rerank 6.599
   7. llm        step 2: end_turn, in 5691 + cache 3351 / out 170 tokens, $0.000688, 1.49 s (first token 0.63 s)
   8. stop       end_turn after 2 step(s), $0.001247, 16.94 s
```

- **EN:** "Every request can be explained afterwards: which model, which tools with which
  arguments, tokens, time per stage, and cost. Here, most of the time went to the reranker,
  and the whole answer cost about a tenth of a cent."
- **UK:** «Кожен запит можна потім пояснити: яка модель, які інструменти з якими
  аргументами, токени, час на кожен етап і ціна. Тут більшість часу пішла на reranker, а
  вся відповідь коштувала приблизно десяту частину цента.»

The rehearsal cost $0.0023 in model calls (steps 1, 2 and the spare question).

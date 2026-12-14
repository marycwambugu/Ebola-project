# 🛡️ EbolaGuard

**A fever-alert wearable and Ebola outbreak tracker: micro:bit → FastAPI → SQLite, with an LLM that answers questions in plain English.**

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Claude API](https://img.shields.io/badge/LLM-Claude%20API-D97757)
![micro:bit](https://img.shields.io/badge/micro%3Abit-MakeCode-00ED00)

In 2026, the rare **Bundibugyo** strain of Ebola caused the largest outbreak in the Democratic Republic of the Congo's history. It spread to more than 11,000 confirmed cases, and no licensed vaccine exists for this strain. Fever is often the first warning sign, so EbolaGuard pairs two things:

1. **A wearable** that checks temperature, beeps at 38 °C or above, and sends its readings to a backend that raises alerts.
2. **An outbreak database** of real daily case and death counts across 76 health zones. You can query it with SQL or just ask questions in plain English.

> ⚠️ **Student prototype, not a medical device.** EbolaGuard is a screening and learning project. It doesn't diagnose anything.

---

## ✨ Features

| | |
|---|---|
| 🌡️ **Fever detection** | Flags readings at 38 °C or above (the WHO Ebola case-definition cut-off). Three high readings in a row raise a **sustained fever** alert. |
| 🌤️ **Weather adjustment** | Shifts each wrist reading to account for outdoor temperature, so cold or hot weather doesn't hide or fake a fever. |
| 🤖 **Ask the data (LLM)** | Ask *"Which zones grew fastest in the last two weeks?"*. Claude writes SQL, the query runs **read-only**, and Claude explains the result. |
| 💬 **Plain-language alerts** | Claude turns an alert into a calm message with clear next steps. Without an API key, it falls back to a template. |
| 📊 **SQL analytics** | Case fatality ratio, weekly new cases, worst-hit and fastest-growing zones, province totals (CTEs and window functions). |
| 📟 **micro:bit wearable** | MakeCode and MicroPython versions. Runs in the free online simulator, no hardware needed. |

## 🏗️ Architecture

```mermaid
flowchart LR
    MB["micro:bit wearable<br/>beeps at 38 °C or above"] -- "temp:NN (serial / CSV)" --> BR[serial_bridge.py]
    BR -- "POST /readings" --> API[FastAPI]
    API --> DB[(SQLite<br/>ebolaguard.db)]
    SR["DRC INSP sitreps<br/>(public CSVs)"] -- etl/load_data.py --> DB
    U[User] -- "POST /ask" --> API
    API <-- "question → SQL → answer" --> LLM[Claude API]
    API -- "read-only SQL" --> DB
```

## 🚀 Quickstart

```bash
git clone https://github.com/marycwambugu/Ebola-project.git
cd Ebola-project
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python etl/load_data.py          # build ebolaguard.db from the outbreak CSVs
python sql/run_queries.py        # print the SQL analyses
pytest                           # run the tests (no API key needed)

uvicorn app.main:app --reload    # start the API
```

Open **http://127.0.0.1:8000/docs** to try every endpoint in your browser.

In a second terminal, send simulated wearable data (including a fever spike) through the whole pipeline:

```bash
python bridge/serial_bridge.py --fake --ambient 15
```

### Turn on the LLM features

```bash
export ANTHROPIC_API_KEY=sk-ant-...          # Windows PowerShell: $env:ANTHROPIC_API_KEY="sk-ant-..."
export EBOLAGUARD_MODEL=claude-haiku-5-5     # optional: cheaper model (default: claude-sonnet-5-5)
```

```bash
curl -X POST http://127.0.0.1:8000/ask -H "Content-Type: application/json" \
     -d '{"question": "Which 5 health zones in Nord-Kivu have the highest death rate?"}'
```

The response includes the `sql` Claude wrote, the raw `rows`, and a plain-English `answer`.

## 🔌 API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/readings` | Send `{device_id, temp_c, ambient_temp_c}`. Returns the adjusted temperature, `is_fever`, `alert` and `beep`. |
| `GET` | `/devices/{id}/readings` | Reading history for one device |
| `GET` | `/alerts` | Open fever alerts (`?only_open=false` for all) |
| `POST` | `/alerts/{id}/ack` | Acknowledge an alert |
| `GET` | `/alerts/{id}/explain` | Plain-language alert message (LLM) |
| `POST` | `/ask` | Plain-English question → SQL → answer (LLM) |
| `GET` | `/outbreak/summary` | Latest national cases, deaths and fatality ratio |
| `GET` | `/outbreak/zones` | Worst-hit health zones (`?province=Ituri`) |
| `GET` | `/outbreak/zones/{zone}/timeseries` | Daily counts for one health zone |
| `GET` | `/outbreak/national/timeseries` | National daily counts |

## 🧠 How the LLM layer stays safe

Letting a model write SQL against your database is risky, so `app/llm.py` adds guardrails:

1. **Grounded prompt:** Claude gets the schema plus notes about the data (for example, that counts are *cumulative*) and must return a single `SELECT`.
2. **Read-only execution:** the query runs on a connection opened in read-only mode, *and* a SQLite authorizer rejects anything that isn't a read. `DELETE`, `UPDATE`, `DROP` and multi-statement tricks are all refused, and tests check this.
3. **Self-correction:** if a query fails, Claude sees the error and gets one retry.
4. **Answers from data only:** the final answer is written from the returned rows, and the SQL is always shown so you can check it.

The tests in `tests/test_llm.py` use a fake client, so the test suite needs no API key and costs nothing.

## 📟 micro:bit wearable

**Try it in the browser (no hardware needed):**

1. Open [makecode.microbit.org](https://makecode.microbit.org) → **New Project** → **JavaScript** tab.
2. Paste in [`microbit/ebolaguard_makecode.ts`](microbit/ebolaguard_makecode.ts).
3. Drag the simulator's **thermometer slider** to 38 °C or above. The screen shows ✗ and beeps; after three high readings it plays a siren.
4. **A** shows the temperature, **B** mutes or unmutes.

There's also a MicroPython version for [python.microbit.org](https://python.microbit.org): [`microbit/ebolaguard_micropython.py`](microbit/ebolaguard_micropython.py).

**Sending readings to the API:**
- **From the simulator:** click *Show data Simulator*, download the CSV, then run `python bridge/serial_bridge.py --csv microbit-data.csv`.
- **From a real micro:bit over USB:** run `python bridge/serial_bridge.py --port COM3` (Mac: `/dev/tty.usbmodem…`).

## 📊 Data

- **Source:** [INRB-UMIE/BDBV2026-Data](https://github.com/INRB-UMIE/BDBV2026-Data) (MIT licence). It's transcribed from the DRC Institut National de Santé Publique daily situation reports. The snapshot in this repo runs through **18 Nov 2026**.
- **Granularity:** cumulative confirmed cases and deaths per **health zone per day**, mapped to provinces using the DRC health-zone shapefile.
- **No patient-level data.** Records of individual infected people are protected health information, and this project doesn't use them.
- **Preliminary figures:** national totals don't always equal the sum of the zones, because that's how the sitreps report them. The data maintainers ask you to contact INRB/INSP before publishing results.
- **To refresh:** copy the latest files from the source repo's `data/insp_sitrep/processed/` into `data/raw/`, then rerun `python etl/load_data.py`.

## 📁 Project structure

```
ebola-guard/
├── app/
│   ├── main.py            FastAPI routes
│   ├── logic.py           fever threshold, weather adjustment, alert rules
│   └── llm.py             Claude: text-to-SQL and alert explanations
├── etl/load_data.py       CSV → SQLite
├── sql/
│   ├── schema.sql         6 tables: outbreak data and wearable data
│   ├── queries.sql        analysis queries
│   └── run_queries.py
├── bridge/serial_bridge.py   micro:bit, simulator CSV or fake data → API
├── microbit/              MakeCode and MicroPython wearable code
├── data/raw/              source CSVs
└── tests/                 pytest: logic and LLM (with a fake client)
```

## ⚠️ Limitations

- **Not a body thermometer:** the micro:bit's built-in sensor measures the processor's temperature, which follows the room. A real wearable needs a skin sensor such as a DS18B20 or MLX90614.
- **Placeholder weather adjustment:** the factor `AMBIENT_K = 0.1` still needs to be fitted from paired readings (wrist sensor, outdoor temperature and a reference thermometer).
- **LLM answers can be wrong:** always check the `sql` field in an `/ask` response.

## 🗺️ Roadmap

- [ ] Calibrate the weather adjustment with real paired readings
- [ ] React dashboard: outbreak curve and a health-zone map
- [ ] Pull outdoor temperature automatically from a weather API
- [ ] Send the API's `beep` decision back to the micro:bit
- [ ] External skin-temperature sensor on a physical micro:bit

## 👩🏾‍💻 Author

**Mary Wambugu**, St. Olaf College

Outbreak data courtesy of INRB-UMIE and the DRC Institut National de Santé Publique.

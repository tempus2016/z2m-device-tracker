# Contributing

Thanks for looking. This page is the short version of what makes a change easy to accept.

## How the repository is laid out

There are two things in here, and they install separately:

- **The app** in `z2m_tracker/`. Python with no framework: `app/main.py` is the entry point: it
  builds the app's state, runs the MQTT client and the scheduler, and loads the rest
  (`app_*.py` for the options and their validators, MQTT handlers, scheduled jobs, demo mode,
  alerts, summaries, replace and feedback, `routes_*.py` for the POST routes, `web_*.py` for the
  web server). `app/tracker.py` keeps the history, as one class spread over the
  `tracker_*.py` mixins. `app/health.py` decides what needs attention, and `app/www/` is the
  sidebar page: `index.html`, `app.css`, and plain scripts in
  `js/`, with no build step: the page loads the main ones in order and the rest when they are
  first needed (`js/lazy.js`). Its Python packages are pinned in `z2m_tracker/requirements.txt`, and its base image in `z2m_tracker/build.yaml`.
- **The integration** in `custom_components/z2m_tracker/`, which reads the app and turns it
  into sensors, plus the dashboard cards in `www/`. Plain JavaScript, no
  build step.

## Checks

```bash
pip install ruff
ruff check custom_components z2m_tracker tests
ruff format --check custom_components z2m_tracker tests
```

The settings are in `pyproject.toml`. CI also checks the app definition with the add-on
linter, builds the app image for both architectures, and runs hassfest and HACS validation
against the integration.

## Tests

The app's logic has a `pytest` suite in `tests/`: the health checks, the tracker's handling
of Zigbee2MQTT messages, saving and loading history (including files from older versions),
the history import, the battery library and the metrics. It needs Python 3.15 and the
packages pinned in `z2m_tracker/requirements.txt`:

```bash
pip install pytest paho-mqtt==2.2.0 PyYAML==6.0.5 websocket-client==1.9.2
python -m pytest
```

Or, with [uv](https://docs.astral.sh/uv/), in one line:

```bash
uv run --no-project --python 3.15 --with pytest --with paho-mqtt==2.2.0 --with PyYAML==6.0.5 --with websocket-client==1.9.2 pytest
```

The tests use a fake clock rather than sleeping, and small made-up files in `tests/fixtures/`.
A change to a health check or to what the tracker stores should come with a test. Anything
that can be a pure function, such as a health check or a piece of history bookkeeping, should
be, so it can be tested without MQTT.

## Load test

`scripts/loadtest.py` measures the app with a big network, with no MQTT broker and no Home
Assistant. It builds a tracker in a temporary folder, feeds it invented Zigbee2MQTT devices
(three in ten are routers) through the same call every MQTT message takes, replays 14 days of
their reports, then prints the size of the page data, the time to build it, the time of a
health checks pass, of saving and loading the files and of handling 1,000 state messages, the
memory used, and the size of the sidebar's own files.

```bash
uv run --no-project --python 3.15 --with paho-mqtt==2.2.0 --with PyYAML==6.0.5 --with websocket-client==1.9.2 python scripts/loadtest.py --devices 50 300 1000
```

- `--days 3` replays less history (faster, smaller files); `--runs 7` is how often each step
  is timed, and the median is shown.
- `--profile` lists the functions each step spends its time in.
- `--http` also starts the app itself on port 8099, on the data just built, and times the
  page's requests. The app is given a broker address nobody listens on and makes no outside
  request.
- `--json` prints everything as JSON, to compare two runs.

The same arguments always build the same network, so run it before and after a change that
should make something faster and put both sets of numbers in the pull request. The replay
of 1,000 devices takes a few minutes. The times depend on the machine: compare runs made on
the same one. It does not measure the browser: how long the page takes to draw needs a real
one.

## Trying a change

- **The app** needs a Home Assistant with the Supervisor (Home Assistant OS or Supervised).
  Copy `z2m_tracker/` into the local apps folder (`/local_apps`, or `/addons` on an older Home Assistant), then install and rebuild it from
  the app store. It needs a source to have anything to show, such as Zigbee2MQTT with an MQTT broker, ZHA or
  Matter. Without one, turn on Demo mode in Settings, Appearance & data.
- **The integration** can go into any Home Assistant's `custom_components/`, but it has
  nothing to read without the app.

## Things to keep in step

- A new app option goes in both `options:` and `schema:` in `z2m_tracker/config.yaml`, in
  `DEFAULT_OPTIONS` in `z2m_tracker/app/app_options.py`, in `z2m_tracker/translations/`, and in
  the table in `z2m_tracker/DOCS.md`.
- The app and the integration share a version number. It is in `z2m_tracker/config.yaml`,
  `z2m_tracker/app/main.py`, `custom_components/z2m_tracker/manifest.json`, `const.py` next to it
  and `www/z2m-tracker-card.js`. They change together, and `tests/test_versions.py` checks them.
- Changes go in both changelogs: `CHANGELOG.md` and `z2m_tracker/CHANGELOG.md`, the copy
  Home Assistant shows in the app store.
- Stored history has to keep loading. A change to what is saved in `/data` must still read
  what the previous version wrote.
- Don't edit `z2m_tracker/app/battery_library.json` by hand. It is rebuilt from the
  [Battery Notes library](https://github.com/andrew-codechimp/HA-Battery-Notes) by
  `python scripts/update_battery_library.py`, and the `Battery library` workflow opens a pull
  request with the weekly refresh. A missing or wrong battery type is fixed upstream there.

## Translations

The app and the integration ship in English, German, Dutch, French, Spanish, Italian, Polish,
Brazilian Portuguese, Swedish, Czech, Hungarian, Russian, Turkish and Simplified Chinese. A language is three files,
each copied from the English one next to it:

| What | English source |
|---|---|
| The sidebar and the dashboard cards | `z2m_tracker/app/www/i18n/en.json` |
| The app's options in Home Assistant | `z2m_tracker/translations/en.yaml` |
| The integration: setup, options, actions, entities | `custom_components/z2m_tracker/translations/en.json` |

[Translations](https://tempus2016.github.io/z2m-device-tracker/translations.html) on the site shows how
much of each language is done and which keys are missing.

Name each copy with the language code Home Assistant uses (`de`, `fr`, `pt-BR`, `zh-Hans`).
The code must match `^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$`. In the sidebar file:

1. Set `language.name` to the language's own name (`Deutsch`), then translate the values.
   Keep every `{placeholder}` as it is. You can move it within the sentence.
2. A value can be an object of plural forms, picked with `Intl.PluralRules` from `{n}`:
   `{"one": "{n} device", "other": "{n} devices"}`. Use the categories your language needs
   (`zero`, `one`, `two`, `few`, `many`, `other`). `other` is required.
3. Leave out any key you don't want to translate. Missing keys fall back to English.

The app lists every file in `www/i18n/` automatically. Settings, Appearance & data, Language picks it, and
Automatic follows the Home Assistant user's profile language. The dashboard cards ask the
integration for the `card.*`, `issue.*`, `unit.*`, `reading.*` and `net.*` keys in the user's
language, which reads them from the app, so the cards and the sidebar share one file. Dates,
times and "2 days ago" come from the browser's `Intl` support, so they need no strings.

`tests/test_translations.py` checks every file against English: no unknown keys, the same
placeholders, and valid plural forms. This test lets a missing key pass, but CI's translation
check does not.

### Reviewing a machine translation

Text nobody had translated yet is filled by machine, so the app does not fall back to English
half way down a page. Those keys are listed per language in a record, and the
[Translations](https://tempus2016.github.io/z2m-device-tracker/translations.html) page shows them
striped as "to review". The app's Settings, Appearance & data, Language shows a short note while the language
in use has any.

| Set | Record of machine-filled keys |
|---|---|
| Sidebar and cards | `z2m_tracker/app/www/i18n/machine/<lang>.json` |
| App options | `z2m_tracker/app/www/i18n/machine/options/<lang>.json` |
| Integration | `z2m_tracker/app/www/i18n/machine/integration/<lang>.json` |

If you speak the language, you can check as many or as few as you like:

1. Open the record for your language to see which keys wait for a check, or run
   `python scripts/i18n_fill.py status` for the numbers.
2. Read the string in the language file and fix it there if it is wrong or reads oddly.
   Keep every `{placeholder}`.
3. Mark the keys you checked, changed or not:
   `python scripts/i18n_fill.py reviewed <lang> <key> [<key> ...]`
   (`reviewed <lang> --all` when you went through the whole language, `--set options` or
   `--set integration` to name one set).
4. Open a pull request with the language file and the record.

Editing a string does not take it out of the record by itself; step 3 does. Don't edit a
record by hand: the tests want it sorted, without duplicates, and only with keys the language
file has. No Python to hand? Say in the pull request which keys you checked and a maintainer
runs the command.

Maintainers fill gaps with the same script (standard library only):
`export <lang> [--set sidebar|options|integration] [--chunk N --index I] [--out file]` writes the
missing strings as `{key: english}`, and `import <lang> <file> [--set ...]` merges the
translated file, refuses strings with changed placeholders, a wrong plural shape, added HTML or
no text, and adds the rest to the record. `status --check` fails while any language misses a
string. CI runs it on every pull request, so new text arrives in every language together with
the feature that needs it.

Home Assistant notifications, the weekly summary and alert events stay in English. So do names
and data that come from Zigbee2MQTT, such as models, binding clusters and history sources, and
the names of the sensors the app adds to each device through MQTT discovery.

### Adding new UI text

Don't write English straight into the sidebar (`index.html`, `js/`) or the cards. Add a key to `en.json` and use one of these:

- `t("key", { name })` returns plain text. Use it for `textContent`, snackbars and confirm
  titles. Wrap it in `esc()` for attributes: `aria-label="${esc(t("common.close"))}"`.
- `th("key", { name: esc(name) })` returns HTML. It escapes the translation, but inserts
  `{vars}` as they are. That lets you pass links or `<b>`, so escape user data yourself.
- `tx("key", vars, fallback)` uses the server's English text when the key doesn't exist.
- Static markup uses `data-t="key"` for text and `data-ta="aria-label=key;title=key"` for attributes.
- In the cards, `T("card.key", vars)` returns plain text; wrap it in `esc()`. A new card key also
  goes in the built-in English list in `custom_components/z2m_tracker/www/z2m-tracker-i18n.js`.

Translate new keys in the same pull request, into every language: `export` the missing strings,
translate them to match the wording already in each file, and `import` them (see above). Run
`python scripts/i18n_fill.py status --check` before you push. It only finds missing strings, so
when you change the meaning of an English string, update its translations by hand as well. If
you can't translate, say so in the pull request and a maintainer fills the languages in.

Text built in Python and shown in the sidebar (health checks, radio advice) also sends
`msg` and `params`. The sidebar looks up `issue.<msg>.title`, `issue.<msg>.detail` or
`radio.finding.<msg>`, and falls back to the English `title`, `detail` or `text`. A new check
should pass a `msg` and its params to `add()` in `health.py`, and add both keys to `en.json`.

## What tends to get pushed back

- **Writing to Zigbee2MQTT without being asked.** The app watches, and changes the network
  only when somebody presses a button. Automatic renames, reconfigures or re-pairs belong in
  an automation the user owns.
- **Reaching the internet.** Everything the app needs ships in the image. A feature that
  needs an online lookup has to make the case for it.
- **Losing history.** A device that has left the network is the point of keeping its history,
  so nothing is pruned just because the device has gone.

## Reporting something

An [issue][issues] with the app version, the Zigbee2MQTT version, what you expected and what
you got is almost always enough. If the app log said anything, that is usually the answer.

[issues]: https://github.com/tempus2016/z2m-device-tracker/issues

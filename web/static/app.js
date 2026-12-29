"use strict";

const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

let book = null;        // latest snapshot from the server or the agent
let dayIndex = 0;
let mine = new Map();   // "doctor|time" -> {text, gone}
let offered = new Set();
let room = null;
let playing = 0;        // increases with every call or sample, which stops the previous one

/* ---------- appointment book ---------- */

const key = (doctor, at) => `${doctor}|${at}`;
const parseDay = (iso) => new Date(`${iso}T12:00:00`);

function drawBook() {
  if (!book) return;
  const day = book.days[dayIndex];
  $("day").textContent = parseDay(day.date).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  $("prev").disabled = dayIndex === 0;
  $("next").disabled = dayIndex === book.days.length - 1;

  const times = [...new Set(Object.values(day.slots).flat())].sort();
  const table = $("book");
  table.replaceChildren();

  const head = table.createTHead().insertRow();
  head.append(cell("th", "Time", "time"));
  for (const doctor of book.doctors) {
    const th = cell("th", doctor.name);
    const kind = document.createElement("small");
    kind.textContent = doctor.visit[0].toUpperCase() + doctor.visit.slice(1);
    th.append(kind);
    th.scope = "col";
    head.append(th);
  }

  const body = table.createTBody();
  let previous = null;
  for (const at of times) {
    const row = body.insertRow();
    if (previous && new Date(at) - new Date(previous) > 30 * 60000) row.className = "gap";
    previous = at;
    const label = cell("th", at.slice(11, 16), "time");
    label.scope = "row";
    row.append(label);
    for (const doctor of book.doctors) {
      const entry = mine.get(key(doctor.id, at));
      const works = day.slots[doctor.id].includes(at);
      if (entry) row.append(cell("td", entry.text, entry.gone ? "gone" : "mine"));
      else if (!works) row.append(cell("td", "", "off"));
      else if (day.taken[doctor.id].includes(at)) row.append(cell("td", "Taken", "taken"));
      else row.append(cell("td", "", offered.has(key(doctor.id, at)) ? "offer" : ""));
    }
  }
}

function cell(tag, text, className = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = className;
  return element;
}

function openDay(at) {
  const index = book.days.findIndex((d) => d.date === at.slice(0, 10));
  if (index >= 0) dayIndex = index;
}

/* ---------- events, the same for live calls and samples ---------- */

function handle(event) {
  switch (event.type) {
    case "snapshot":
      book = event;
      $("clinic").textContent = event.clinic;
      dayIndex = Math.min(dayIndex, book.days.length - 1);
      break;
    case "say":
      addLine(event.who, event.text);
      break;
    case "step":
      addLine("step", event.text);
      break;
    case "offer":
      offered = new Set(event.slots.map((at) => key(event.doctor, at)));
      openDay(event.slots[0]);
      break;
    case "requested":
    case "moved":
      offered.clear();
      mine.set(key(event.doctor, event.at), { text: `${event.patient} (waiting)`, gone: false });
      openDay(event.at);
      addLine("step", `${event.type === "requested" ? "Request received for" : "Request to move to"} ${event.when}`);
      addNote({ topic: `Request ${event.number} for ${event.owner}`, details: `${event.when}. Confirm or decline by ${event.respond_by}.` });
      break;
    case "cancelled":
      mine.set(key(event.doctor, event.at), { text: event.patient, gone: true });
      if (!event.quiet) {
        openDay(event.at);
        addLine("step", `Cancelled ${event.when}`);
      }
      break;
    case "note":
      addNote(event);
      break;
    case "emergency":
      offered.clear();
      $("alarm").textContent = `Booking stopped: ${event.flag}. The caller is told to get emergency help.`;
      $("alarm").hidden = false;
      break;
  }
  drawBook();
  // On a phone the doctor's column may be out of view.
  const entry = document.querySelector("td.mine");
  if (entry) entry.closest(".scroll").scrollLeft = entry.offsetLeft - 90;
}

function addLine(who, text) {
  const line = document.createElement("li");
  line.className = who;
  if (who !== "step") line.append(cell("span", who === "agent" ? "Receptionist: " : "Caller: ", "who"));
  line.append(text);
  $("transcript").append(line);
  $("transcript").scrollTop = $("transcript").scrollHeight;
}

function addNote(event) {
  $("notes").querySelector(".empty")?.remove();
  const note = document.createElement("li");
  if (event.urgent) note.className = "urgent";
  note.append(cell("strong", event.topic), event.details);
  $("notes").prepend(note);
}

function reset() {
  playing += 1;
  dayIndex = 0;
  mine = new Map();
  offered = new Set();
  $("transcript").replaceChildren();
  $("notes").replaceChildren(cell("li", "Requests, messages and urgent calls appear here.", "empty"));
  $("alarm").hidden = true;
  document.querySelectorAll("#samples button").forEach((b) => b.setAttribute("aria-pressed", "false"));
  return playing;
}

/* ---------- sample calls ---------- */

async function playSample(id, button) {
  await hangUp();
  const run = reset();
  button.setAttribute("aria-pressed", "true");
  $("status").textContent = "Playing a sample call.";
  const response = await fetch(`/api/samples/${id}`);
  if (!response.ok) {
    $("status").textContent = "The sample did not load. Reload the page and try again.";
    return;
  }
  const speed = new URLSearchParams(location.search).get("speed") || 1;
  for (const event of await response.json()) {
    if (run !== playing) return;
    handle(event);
    const pause = event.type === "say" ? 900 + event.text.length * 32 : event.type === "snapshot" ? 0 : 700;
    await wait(pause / speed);
  }
  if (run === playing) $("status").textContent = "Sample finished.";
}

/* ---------- live calls ---------- */

async function startCall() {
  const run = reset();
  const talk = $("talk");
  talk.disabled = true;
  $("status").textContent = "Connecting. Allow the microphone if your browser asks.";
  try {
    const response = await fetch("/api/call", { method: "POST" });
    const answer = await response.json();
    if (!response.ok) throw new Error(answer.detail);

    const call = new LivekitClient.Room({ adaptiveStream: true });
    room = call;
    const events = LivekitClient.RoomEvent;
    const decoder = new TextDecoder();
    let answered = false;

    call.on(events.DataReceived, (data, _from, _kind, topic) => {
      if (topic !== "clinic") return;
      answered = true;
      handle(JSON.parse(decoder.decode(data)));
    });
    call.on(events.TrackSubscribed, (track) => {
      if (track.kind === "audio") document.body.append(track.attach());
    });
    call.on(events.TrackUnsubscribed, (track) => track.detach().forEach((el) => el.remove()));
    call.on(events.Disconnected, () => {
      if (room !== call) return;
      room = null;
      showIdle("Call ended.");
    });

    await call.connect(answer.url, answer.token);
    await call.startAudio();
    await call.localParticipant.setMicrophoneEnabled(true);
    talk.textContent = "End call";
    talk.classList.add("on");
    talk.disabled = false;
    $("status").textContent = "Connected. Waiting for the receptionist.";

    for (let i = 0; i < 40 && !answered; i += 1) await wait(500);
    if (run !== playing || room !== call) return;
    if (answered) {
      $("status").textContent = "On the call. Speak normally.";
    } else {
      await hangUp();
      $("status").textContent = "The receptionist did not answer. Check that agent.py is running, or play a sample call.";
    }
  } catch (error) {
    await hangUp();
    showIdle(
      error.name === "NotAllowedError"
        ? "The microphone is blocked. Allow it in your browser settings and call again."
        : error.message || "The call did not connect. Try again."
    );
  }
}

async function hangUp() {
  const call = room;
  room = null;
  if (call) await call.disconnect();
  showIdle("");
}

function showIdle(message) {
  const talk = $("talk");
  talk.textContent = "Talk to the receptionist";
  talk.classList.remove("on");
  talk.disabled = !liveReady;
  $("status").textContent = message;
}

/* ---------- start ---------- */

let liveReady = false;

async function begin() {
  $("prev").onclick = () => { dayIndex -= 1; drawBook(); };
  $("next").onclick = () => { dayIndex += 1; drawBook(); };
  $("talk").onclick = async () => {
    if (!room) return startCall();
    await hangUp();
    $("status").textContent = "Call ended.";
  };

  const info = await (await fetch("/api/start")).json();
  liveReady = info.live;
  handle(info.snapshot);
  showIdle(liveReady ? "" : "Live calls are not set up here yet. The sample calls below work.");
  for (const sample of info.samples) {
    const button = cell("button", sample.title);
    button.type = "button";
    button.setAttribute("aria-pressed", "false");
    button.onclick = () => playSample(sample.id, button);
    const item = document.createElement("li");
    item.append(button);
    $("samples").append(item);
  }
}

begin();

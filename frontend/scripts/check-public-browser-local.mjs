const port = process.env.CDP_PORT ?? '9224';
const testUrl =
  process.env.TEST_URL ?? 'https://frontend-azure-beta-85.vercel.app/?v=browser-local-check';

async function getJson(url, init = undefined) {
  const response = await fetch(url, init);
  if (!response.ok) throw new Error(`${url} returned ${response.status}`);
  return response.json();
}

const created = await getJson(
  `http://127.0.0.1:${port}/json/new?${encodeURIComponent(testUrl)}`,
  { method: 'PUT' },
);
const ws = new WebSocket(created.webSocketDebuggerUrl);
let id = 0;
const pending = new Map();

ws.onmessage = (event) => {
  const message = JSON.parse(event.data);
  if (!message.id || !pending.has(message.id)) return;
  const { resolve, reject } = pending.get(message.id);
  pending.delete(message.id);
  if (message.error) reject(new Error(JSON.stringify(message.error)));
  else resolve(message.result);
};

await new Promise((resolve, reject) => {
  ws.onopen = resolve;
  ws.onerror = reject;
});

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const messageId = ++id;
    pending.set(messageId, { resolve, reject });
    ws.send(JSON.stringify({ id: messageId, method, params }));
  });
}

await send('Runtime.enable');
await send('Page.enable');
await send('Page.bringToFront');
await delay(8000);

const before = await evaluate(`({
  text: document.body.innerText,
  buttons: [...document.querySelectorAll('button')].map((button) => ({
    text: button.innerText,
    disabled: button.disabled,
    aria: button.getAttribute('aria-label'),
  })),
})`);
const startButton = before.buttons.find(
  (button) => button.text.includes('Start') || button.aria === 'Start selected camera',
);
if (!startButton || startButton.disabled) {
  throw new Error(`Start unavailable: ${JSON.stringify(before.buttons)}`);
}

await send('Runtime.evaluate', {
  expression: `[...document.querySelectorAll('button')]
    .find((button) => button.innerText.includes('Start') || button.getAttribute('aria-label') === 'Start selected camera')
    .click()`,
});
await delay(14000);

const after = await evaluate(`({
  text: document.body.innerText,
  videos: [...document.querySelectorAll('video')].map((video) => ({
    width: video.videoWidth,
    height: video.videoHeight,
    readyState: video.readyState,
    paused: video.paused,
  })),
  errors: [...document.querySelectorAll('[role="alert"]')].map((element) => element.innerText),
})`);

console.log(JSON.stringify(after, null, 2));
ws.close();

async function evaluate(expression) {
  const result = await send('Runtime.evaluate', {
    expression,
    returnByValue: true,
  });
  return result.result.value;
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

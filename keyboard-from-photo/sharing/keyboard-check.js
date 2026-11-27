// Whether a shared photo shows a keyboard, decided on the server so it cannot be skipped: Workers AI's
// image classifier (ResNet-50, trained on ImageNet's thousand everyday things, among them "computer
// keyboard", "typewriter keyboard", "space bar" and "laptop") reads the very JPEG that
// would be stored. The reader's own mask cannot do it: trained only on keyboards, it finds one in a
// photo of a mug (9 of 121 mug photos passed its strictest setting while 17 of 330 keyboards failed,
// 2026-11-27).
//
// A photo is a keyboard when the keyboard classes' summed score reaches THRESHOLD. "Notebook" and
// "desktop computer" do not count, though most laptops and old computers are only those: a phone
// screen and two children holding a tablet were "notebook" (0.38, 0.97), plain monitors "desktop
// computer". README.md records how this was chosen.

export const MODEL = "@cf/microsoft/resnet-50";
export const THRESHOLD = 0.2;
const KEYBOARDISH = /keyboard|keypad|space ?bar|typewriter|laptop/i;

const sum = (labels, re) => {
  let s = 0;
  for (const { label, score } of labels ?? []) if (re.test(String(label)) && Number.isFinite(score)) s += score;
  return Math.min(1, s);
};

// labels: [{ label, score }] as the model answers. Returns the keyboard classes' summed score.
export const keyboardScore = (labels) => sum(labels, KEYBOARDISH);

// Whether the classifier's answer is a keyboard.
export const isKeyboard = (labels) => keyboardScore(labels) >= THRESHOLD;

// The classifier's answer for JPEG bytes, and whether it is a keyboard.
export async function checkKeyboard(env, bytes) {
  const labels = await env.AI.run(MODEL, { image: [...new Uint8Array(bytes)] });
  return { keyboard: isKeyboard(labels), score: Math.round(keyboardScore(labels) * 1000) / 1000, labels };
}

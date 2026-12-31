#define SW 2
#define DT 3
#define CLK 4

// digital pins first, then analog
const int buttonPins[] = {5, 6, 7, 8, 9, 10, 11, 12, A0, A1, A2, A3, A4, A5};
const int buttonCount = 14;

int counter = 0;
int currentStateCLK;
int lastStateCLK;

void setup() {
  Serial.begin(9600);

  // Encoder
  pinMode(CLK, INPUT);
  pinMode(DT, INPUT);
  pinMode(SW, INPUT_PULLUP);
  lastStateCLK = digitalRead(CLK);

  // Buttons
  for (int i = 0; i < buttonCount; i++) {
    pinMode(buttonPins[i], INPUT_PULLUP);
  }
}

void loop() {
  // Encoder rotation
  currentStateCLK = digitalRead(CLK);
  if (currentStateCLK != lastStateCLK) {
    if (digitalRead(DT) != currentStateCLK) {
      counter++;
    } else {
      counter--;
    }
    Serial.println("V_" + String(counter));
  }
  lastStateCLK = currentStateCLK;

  // Encoder press = mute
  if (digitalRead(SW) == LOW) {
    Serial.println("M");
    delay(200);
  }

  // Buttons
  for (int i = 0; i < buttonCount; i++) {
    if (digitalRead(buttonPins[i]) == LOW) {
      Serial.println(i + 1);
      delay(200);
    }
  }
}
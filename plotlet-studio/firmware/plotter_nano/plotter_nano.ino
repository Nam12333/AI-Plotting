#include <Servo.h>
#include <stdlib.h>
#include <string.h>

Servo penServo;

// Schrittmotoren
const byte motorX[4] = {9, 8, 7, 6};
const byte motorY[4] = {2, 3, 4, 5};

// Servo
const byte SERVO_PIN = 10;

// Nur für den Start: Stift anheben. Die Winkel zum Plotten kommen von der Software
// (Plotlet Studio -> Maschine -> Winkel oben / unten), z. B. unten 26, oben 90.
const int PEN_UP = 90;

// ---- Geschwindigkeit ----
// Millisekunden pro Motorphase (4 Phasen = 1 Schritt).
// 4 = langsam/sicher, 3 = schneller, 2 = sehr schnell (testen, ob Schritte verloren gehen)
const int STEP_DELAY = 3;

// Wartezeit nach einer Stiftbewegung in ms (SG90 braucht ca. 150 ms für 60°)
const int PEN_DELAY = 200;

// Beide Achsen in einem gemeinsamen 4-Phasen-Takt bewegen.
// dirX / dirY: -1, 0 (steht still) oder 1
void stepBoth(int dirX, int dirY) {
  for (int i = 0; i < 4; i++) {
    if (dirX != 0) {
      int coil = (-dirX > 0) ? i : (3 - i);   // X ist wie im Original umgekehrt
      for (int j = 0; j < 4; j++) digitalWrite(motorX[j], j == coil ? HIGH : LOW);
    }
    if (dirY != 0) {
      int coil = (dirY > 0) ? i : (3 - i);
      for (int j = 0; j < 4; j++) digitalWrite(motorY[j], j == coil ? HIGH : LOW);
    }
    delay(STEP_DELAY);
  }
}

// Relative Bewegung in X und Y; schräge Linien fahren beide Achsen gleichzeitig
void moveRelative(long dx, long dy) {
  long stepsX = labs(dx);
  long stepsY = labs(dy);

  long total = max(stepsX, stepsY);

  if (total == 0) return;

  int directionX = dx >= 0 ? 1 : -1;
  int directionY = dy >= 0 ? -1 : 1;

  long errorX = 0;
  long errorY = 0;

  for (long i = 0; i < total; i++) {
    errorX += stepsX;
    errorY += stepsY;

    int sx = 0, sy = 0;
    if (errorX >= total) { sx = directionX; errorX -= total; }
    if (errorY >= total) { sy = directionY; errorY -= total; }

    stepBoth(sx, sy);
  }
}

// Befehle der Plotlet-Software verarbeiten
void processCommand(char *command) {

  // Bewegungsbefehl: l100,50
  if (command[0] == 'l') {
    char *comma = strchr(command, ',');

    if (comma != NULL) {
      *comma = '\0';

      long x = atol(command + 1);
      long y = atol(comma + 1);

      moveRelative(x, y);

      Serial.print("OK\n");
    } else {
      Serial.println("ERR");
    }
  }

  // Z<winkel> = Servo direkt auf diesen Winkel fahren (wie im Original-Plotlet)
  else if (command[0] == 'Z') {
    int angle = atoi(command + 1);
    penServo.write(constrain(angle, 0, 180));
    delay(PEN_DELAY);
    Serial.print("OK\n");
  }

  else {
    Serial.println("ERR");
  }
}

char inputBuffer[64];
byte bufferPosition = 0;

void setup() {
  Serial.begin(115200);

  for (int i = 0; i < 4; i++) {
    pinMode(motorX[i], OUTPUT);
    pinMode(motorY[i], OUTPUT);

    digitalWrite(motorX[i], LOW);
    digitalWrite(motorY[i], LOW);
  }

  penServo.attach(SERVO_PIN);

  // Beim Einschalten Stift anheben
  penServo.write(PEN_UP);
  delay(500);
}

void loop() {
  while (Serial.available() > 0) {
    char character = Serial.read();

    if (character == '\n') {
      inputBuffer[bufferPosition] = '\0';

      if (bufferPosition > 0) {
        processCommand(inputBuffer);
      }

      bufferPosition = 0;
    }
    else if (character != '\r') {
      if (bufferPosition < sizeof(inputBuffer) - 1) {
        inputBuffer[bufferPosition++] = character;
      }
      else {
        bufferPosition = 0;
      }
    }
  }
}

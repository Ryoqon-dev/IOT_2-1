/*
  HC06_MultiLED_Controller_4equip_fixed.ino

  Protocol used by main.py:
    S:1010  -> equipment0=1, equipment1=0, equipment2=1, equipment3=0

  LED behavior:
    occupied 1 -> red ON, green OFF
    empty    0 -> red OFF, green ON

  Pin mapping:
    Equipment 0 -> Red 3, Green 4
    Equipment 1 -> Red 5, Green 6
    Equipment 2 -> Red 7, Green 8
    Equipment 3 -> Red 9, Green 10

  HC-06:
    HC-06 TX -> Arduino pin 11 (RX)
    HC-06 RX -> Arduino pin 12 (TX)
*/

#include <Arduino.h>
#include <SoftwareSerial.h>

const byte EQUIPMENT_COUNT = 4;

const byte RED_PINS[EQUIPMENT_COUNT] = {3, 5, 7, 9};
const byte GREEN_PINS[EQUIPMENT_COUNT] = {4, 6, 8, 10};

const byte BT_RX_PIN = 11;
const byte BT_TX_PIN = 12;
SoftwareSerial BTSerial(BT_RX_PIN, BT_TX_PIN);

char usbBuffer[24];
char btBuffer[24];
byte usbLen = 0;
byte btLen = 0;
unsigned long usbLastByteAt = 0;
unsigned long btLastByteAt = 0;

void setEquipment(byte index, byte occupied);
void setAll(byte occupied);
void handleCommand(char *cmd);
void readStream(Stream &stream, char *buffer, byte &length, unsigned long &lastByteAt);
void flushCommand(char *buffer, byte &length);
void trimCommand(char *cmd);
bool startsWith(const char *text, const char *prefix);
int findChar(const char *text, char target);

void setEquipment(byte index, byte occupied) {
  if (index >= EQUIPMENT_COUNT) return;

  digitalWrite(RED_PINS[index], occupied ? HIGH : LOW);
  digitalWrite(GREEN_PINS[index], occupied ? LOW : HIGH);

  Serial.print("Equipment ");
  Serial.print(index);
  Serial.print(" = ");
  Serial.println(occupied ? "occupied" : "empty");
}

void setAll(byte occupied) {
  for (byte i = 0; i < EQUIPMENT_COUNT; i++) {
    setEquipment(i, occupied);
  }
}

void handleCommand(char *cmd) {
  trimCommand(cmd);
  if (cmd[0] == '\0') return;

  Serial.print("handleCommand(): '");
  Serial.print(cmd);
  Serial.println("'");

  if (cmd[1] == '\0') {
    if (cmd[0] == '0' || cmd[0] == '1') {
      setEquipment(0, cmd[0] == '1');
      return;
    }
    if (cmd[0] == 'c') {
      digitalWrite(GREEN_PINS[0], LOW);
      digitalWrite(RED_PINS[0], LOW);
      Serial.println("Equipment 0 = ALL OFF");
      return;
    }
    if (cmd[0] == 'a') {
      digitalWrite(GREEN_PINS[0], HIGH);
      digitalWrite(RED_PINS[0], HIGH);
      Serial.println("Equipment 0 = ALL ON");
      return;
    }
  }

  if (startsWith(cmd, "ALL:")) {
    if (cmd[4] == '0' || cmd[4] == '1') {
      setAll(cmd[4] == '1');
    }
    return;
  }

  if (startsWith(cmd, "S:")) {
    for (byte i = 0; i < EQUIPMENT_COUNT && cmd[i + 2] != '\0'; i++) {
      if (cmd[i + 2] == '0' || cmd[i + 2] == '1') {
        setEquipment(i, cmd[i + 2] == '1');
      }
    }
    return;
  }

  if (cmd[0] == 'E') {
    int separator = findChar(cmd, ':');
    if (separator > 1 && (cmd[separator + 1] == '0' || cmd[separator + 1] == '1')) {
      byte index = (byte)atoi(cmd + 1);
      setEquipment(index, cmd[separator + 1] == '1');
      return;
    }
  }

  int separator = findChar(cmd, ':');
  if (separator > 0 && (cmd[separator + 1] == '0' || cmd[separator + 1] == '1')) {
    byte index = (byte)atoi(cmd);
    setEquipment(index, cmd[separator + 1] == '1');
    return;
  }

  bool pure = true;
  for (int i = 0; cmd[i] != '\0'; i++) {
    if (cmd[i] != '0' && cmd[i] != '1') {
      pure = false;
      break;
    }
  }

  if (pure) {
    for (byte i = 0; i < EQUIPMENT_COUNT && cmd[i] != '\0'; i++) {
      setEquipment(i, cmd[i] == '1');
    }
    return;
  }

  Serial.print("Unknown command: ");
  Serial.println(cmd);
}

void flushCommand(char *buffer, byte &length) {
  if (length == 0) return;

  buffer[length] = '\0';
  Serial.print("Command received: ");
  Serial.println(buffer);
  handleCommand(buffer);
  length = 0;
}

void readStream(Stream &stream, char *buffer, byte &length, unsigned long &lastByteAt) {
  while (stream.available()) {
    char c = (char)stream.read();
    lastByteAt = millis();

    if (c == '\n' || c == '\r') {
      flushCommand(buffer, length);
      continue;
    }

    if (length < 23) {
      buffer[length++] = c;
    } else {
      Serial.println("Command buffer overflow; clearing buffer.");
      length = 0;
    }
  }

  if (length > 0 && (millis() - lastByteAt > 50)) {
    flushCommand(buffer, length);
  }
}

void trimCommand(char *cmd) {
  byte start = 0;
  while (cmd[start] == ' ' || cmd[start] == '\t') start++;

  if (start > 0) {
    byte i = 0;
    while (cmd[start] != '\0') cmd[i++] = cmd[start++];
    cmd[i] = '\0';
  }

  int end = strlen(cmd) - 1;
  while (end >= 0 && (cmd[end] == ' ' || cmd[end] == '\t')) {
    cmd[end--] = '\0';
  }
}

bool startsWith(const char *text, const char *prefix) {
  while (*prefix) {
    if (*text++ != *prefix++) return false;
  }
  return true;
}

int findChar(const char *text, char target) {
  for (int i = 0; text[i] != '\0'; i++) {
    if (text[i] == target) return i;
  }
  return -1;
}

void setup() {
  Serial.begin(9600);
  BTSerial.begin(9600);

  for (byte i = 0; i < EQUIPMENT_COUNT; i++) {
    pinMode(RED_PINS[i], OUTPUT);
    pinMode(GREEN_PINS[i], OUTPUT);
    setEquipment(i, 0);
  }

  Serial.println("LED receiver ready.");
  Serial.println("Commands: 0,1,a,c, E0:1, ALL:0, S:1010, 1010, index:val");
}

void loop() {
  readStream(Serial, usbBuffer, usbLen, usbLastByteAt);
  readStream(BTSerial, btBuffer, btLen, btLastByteAt);
}

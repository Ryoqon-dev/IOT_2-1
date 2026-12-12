/*
  HC06_MultiLED_Controller_4equip_fixed.ino

  Protocol used by main.py:
    M:10--  -> monitoring snapshot, refreshed every second
    S:1010  -> manual LED test

  LED behavior:
    occupied 1 -> red ON, green OFF
    empty    0 -> red OFF, green ON
    unknown  - -> both OFF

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
const unsigned long MONITOR_TIMEOUT_MS = 5000;

const byte RED_PINS[EQUIPMENT_COUNT] = {3, 5, 7, 9};
const byte GREEN_PINS[EQUIPMENT_COUNT] = {4, 6, 8, 10};

const byte BT_RX_PIN = 11;
const byte BT_TX_PIN = 12;
SoftwareSerial BTSerial(BT_RX_PIN, BT_TX_PIN);

struct CommandBuffer {
  char text[24];
  byte length;
  bool discarding;
  unsigned long lastByteAt;
};

CommandBuffer usbBuffer = {};
CommandBuffer btBuffer = {};
char equipmentStates[EQUIPMENT_COUNT] = {};
bool monitorActive = false;
unsigned long monitorUpdatedAt = 0;

void setEquipment(byte index, char state);
void setAll(char state);
void handleCommand(char *cmd);
void readStream(Stream &stream, CommandBuffer &buffer);
void flushCommand(CommandBuffer &buffer);
void trimCommand(char *cmd);
bool applyStates(const char *states);
bool applySingle(const char *command);
bool applyMonitorStates(const char *states);

void setEquipment(byte index, char state) {
  if (index >= EQUIPMENT_COUNT || equipmentStates[index] == state) return;
  equipmentStates[index] = state;

  digitalWrite(RED_PINS[index], state == '1' || state == 'a' ? HIGH : LOW);
  digitalWrite(GREEN_PINS[index], state == '0' || state == 'a' ? HIGH : LOW);

  Serial.print("Equipment ");
  Serial.print(index);
  Serial.print(" = ");
  Serial.println(state);
}

void setAll(char state) {
  for (byte i = 0; i < EQUIPMENT_COUNT; i++) {
    setEquipment(i, state);
  }
}

void handleCommand(char *cmd) {
  trimCommand(cmd);
  if (cmd[0] == '\0') return;

  if (strncmp(cmd, "M:", 2) == 0) {
    if (!applyMonitorStates(cmd + 2)) Serial.println("Invalid monitoring state");
    return;
  }

  Serial.print("handleCommand(): '");
  Serial.print(cmd);
  Serial.println("'");

  if (cmd[1] == '\0') {
    if (cmd[0] == '0' || cmd[0] == '1' || cmd[0] == 'a' || cmd[0] == 'c') {
      setEquipment(0, cmd[0] == 'c' ? '-' : cmd[0]);
      return;
    }
  }

  if (strcmp(cmd, "ALL:0") == 0 || strcmp(cmd, "ALL:1") == 0) {
    setAll(cmd[4]);
    return;
  }

  const char *states = strncmp(cmd, "S:", 2) == 0 ? cmd + 2 : cmd;
  if (applyStates(states) || applySingle(cmd)) return;

  Serial.print("Unknown command: ");
  Serial.println(cmd);
}

bool applyStates(const char *states) {
  size_t length = strlen(states);
  if (length == 0 || length > EQUIPMENT_COUNT) return false;
  for (byte i = 0; i < length; i++) {
    if (states[i] != '0' && states[i] != '1') return false;
  }
  for (byte i = 0; i < length; i++) {
    setEquipment(i, states[i]);
  }
  return true;
}

bool applySingle(const char *command) {
  if (*command == 'E') command++;
  if (*command < '0' || *command > '9') return false;

  byte index = 0;
  while (*command >= '0' && *command <= '9') {
    index = index * 10 + (*command++ - '0');
    if (index >= EQUIPMENT_COUNT) return false;
  }
  if (*command++ != ':' || (*command != '0' && *command != '1') || command[1] != '\0') {
    return false;
  }
  setEquipment(index, *command);
  return true;
}

bool applyMonitorStates(const char *states) {
  if (strlen(states) != EQUIPMENT_COUNT) return false;
  for (byte i = 0; i < EQUIPMENT_COUNT; i++) {
    if (states[i] != '0' && states[i] != '1' && states[i] != '-') return false;
  }
  for (byte i = 0; i < EQUIPMENT_COUNT; i++) {
    setEquipment(i, states[i]);
  }
  monitorUpdatedAt = millis();
  monitorActive = strcmp(states, "----") != 0;
  return true;
}

void flushCommand(CommandBuffer &buffer) {
  if (!buffer.discarding && buffer.length > 0) {
    buffer.text[buffer.length] = '\0';
    handleCommand(buffer.text);
  }
  buffer.length = 0;
  buffer.discarding = false;
}

void readStream(Stream &stream, CommandBuffer &buffer) {
  while (stream.available()) {
    char c = (char)stream.read();
    buffer.lastByteAt = millis();

    if (c == '\n' || c == '\r') {
      flushCommand(buffer);
    } else if (!buffer.discarding) {
      if (c != '\0' && buffer.length < sizeof(buffer.text) - 1) {
        buffer.text[buffer.length++] = c;
      } else {
        Serial.println("Invalid or overlong command; discarding until end of line.");
        buffer.discarding = true;
      }
    }
  }

  if ((buffer.length > 0 || buffer.discarding) && millis() - buffer.lastByteAt > 50) {
    flushCommand(buffer);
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

  size_t length = strlen(cmd);
  while (length > 0 && (cmd[length - 1] == ' ' || cmd[length - 1] == '\t')) {
    cmd[--length] = '\0';
  }
}

void setup() {
  Serial.begin(9600);
  BTSerial.begin(9600);

  for (byte i = 0; i < EQUIPMENT_COUNT; i++) {
    pinMode(RED_PINS[i], OUTPUT);
    pinMode(GREEN_PINS[i], OUTPUT);
    setEquipment(i, '-');
  }

  Serial.println("LED receiver ready.");
  Serial.println("Commands: M:10--, 0,1,a,c, E0:1, ALL:0, S:1010, 1010, index:val");
}

void loop() {
  readStream(Serial, usbBuffer);
  readStream(BTSerial, btBuffer);
  if (monitorActive && millis() - monitorUpdatedAt >= MONITOR_TIMEOUT_MS) {
    monitorActive = false;
    setAll('-');
    Serial.println("Monitoring timeout: LEDs off");
  }
}

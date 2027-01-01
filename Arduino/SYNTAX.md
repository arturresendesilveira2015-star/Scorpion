int4 a = 7;
uint4 a = 10;
int8 a = 10;
uint8 a = 10;
int16 a = 10;
uint16 a = 10;
int32 a = 10;
uint32 a = 10;
int64 a = 10;
uint64 a = 10;
float a = 10.0;
double a = 10.0;
quad a = 10.0;
decimal a = 10.0;
doubleDecimal a = 10.0;
bool a = false;
String a = "aa";
char a = "a";
list[10, type] a;
list_func[10, int32] m():
end;
all a = 10;

type_func a(parameters):
end what returning;

type_func a(parameters):
    return;
end what returning;

while a < 10:
end;

while a < 10:
    return;
end;

if a < 10:
end;

if a < 10:
else:
end;

if a < 10:
elif a < 10:
else:
end;

for (int8 i = 0; i < 10; i++):
end;

for (int8 i = 0; i < 10; i++):
    return;
end;

class a:
    int8 b = 0;
    int8_func c():
    end 10;
end;

import a from x
import a

define a 10

print();
available();
read();

cpp("cpp code");
asm("asm board code");

time.boot();
time.delay(1000, 0); // 0 = MS

// Comment

/*
Comment
*/

gpio.begin(6, OUTPUT, ANALOG);
gpio.begin(7, INPUT, ANALOG);
gpio.write(6, 122);
gpio.read(7);

wifi.exists("Name");
wifi.connect("Name", "Password", BufferSize);
wifi.isConnected();
wifi.ip();
wifi.signal();
wifi.target("192.168.1.50", 8888);
wifi.clear();
wifi.buffer[0] = 10;
wifi.writeText(1, "Texto");
wifi.send();
wifi.receive();
wifi.readText(1, 5);
wifi.disconnect();

bt.start("NomeESP32", BufferSize);
bt.isConnected();
bt.clear();
bt.buffer[0] = 10;
bt.writeText(1, "Texto");
bt.send();
bt.receive();
bt.readText(1, 5);
bt.stop();

thread.create(ID, function);
thread.stop(ID);

// Indentation is not necessary. A return statement exits the current block
// without returning a value; end value; returns a value.

// Start with:

head:
    // Void setup
end;

body:
    // Void loop
end;

// The environment is the rest of the code that is not in head or body.

e.g.:

import math

head:
    float a = 10.0;
    float b = 0.0;
end;

body:
    print(math.cos(a));
end;

e.g.:

import math

float c = 10.0;

head:
    float a = 10.0;
    float b = 0.0;
end;

body:
    print(math.cos(a));
end;

Environment error: variables cannot be declared in the environment.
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
read();

cpp("cpp code");
asm("asm board code");

time.boot();
time.delay(1000, 0); // 0 = MS

// Comentary

/*
Comentary
*/

thread.create(ID, function);
thread.stop(ID);

// Do not necessery indentation, return do not return any value, only end

// Start with:

head:
    // Executed once in int main()
end;

body:
    // Executed repeatedly inside while (true)
end;

// Environment is the rest of the code that is not in head or body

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

Environment error, variables can't be declared at environment.
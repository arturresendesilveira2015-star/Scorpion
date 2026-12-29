### How to Compile

1. Create your main `.scp` file (e.g., `test.scp`).
2. If you are importing any other `.scp` libraries or other `.scp` files, place them inside a folder named `lib` in the same directory as your main file:
   ```text
   MyProject/
   ├── test.scp
   └── lib/
       └── my_library.scp
   ```
3. Use either `translate.py` (with Python) or the standalone `ScorpionIno.exe` generated via PyInstaller to compile your code.
4. Run one of the following commands in your terminal:

**Using Python:**
```powershell
python "path to\translate.py" test.scp main.ino
```

**Using Scorpion.exe (Windows PowerShell):**
```powershell
& "path to\ScorpionIno.exe" test.scp main.ino
```
*(Note: In Windows PowerShell, the `&` symbol is required if the path to `ScorpionIno.exe` contains spaces. In Command Prompt / CMD, omit the `&`.)*
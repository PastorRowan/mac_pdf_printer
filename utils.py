def check_pstopdf():

    print("\nTesting if pstopdf is installed...")

    pstopdf = shutil.which("pstopdf")

    if not pstopdf and os.path.exists("/usr/bin/pstopdf"):
        pstopdf = "/usr/bin/pstopdf"

    if not pstopdf:
        print("ERROR: pstopdf not found.")
        return None

    if not os.access(pstopdf, os.X_OK):
        print("ERROR: pstopdf is not executable.")
        return None

    print(f"SUCCESS: Found pstopdf at: {pstopdf}")

    return pstopdf

def ask_filename():

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    try:
        filename = filedialog.asksaveasfilename(
            title="Save Converted PDF",
            initialdir=save_dir,
            initialfile="print.pdf",
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf")]
        )

        return filename if filename else None

    finally:
        root.destroy()

def receive_print_job(conn, address, pstopdf):

    print(f"\nPrint job received from {address}")

    data = b""

    while True:
        chunk = conn.recv(65536)

        if not chunk:
            break

        data += chunk

    if not data:
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    psFileName = f"print_{timestamp}.ps"
    psFilePath = os.path.join(save_dir, psFileName)

    with open(psFilePath, "wb") as f:
        f.write(data)

    print(f"Saved PostScript file: {psFilePath}")
    print(f"Size: {len(data)} bytes")

    if not pstopdf:
        print("Cannot convert: pstopdf unavailable.")
        return

    print("\nWaiting for filename...")

    try:
        pdfFilePath = ask_filename()
    except Exception as e:
        print(f"Filename dialog failed: {e}")
        return

    if pdfFilePath is None:
        print("PDF conversion cancelled. Waiting for next print job...")
        return

    if not pdfFilePath:
        print("PDF conversion cancelled.")
        return

    print(f"Converting to PDF: {pdfFilePath}")

    try:

        result = subprocess.run(
            [
                pstopdf,
                psFilePath,
                "-o",
                pdfFilePath
            ],
            capture_output=True,
            text=True,
            timeout=120
        )

        if result.returncode == 0 and os.path.exists(pdfFilePath):

            print(f"PDF successfully created: {pdfFilePath}")
            print(f"PDF size: {os.path.getsize(pdfFilePath)} bytes")

        else:

            print("PDF conversion failed:")
            print(result.stderr)

    except Exception as e:

        print(f"Conversion error: {e}")


def main():

    global save_dir

    save_dir = ask_output_directory()

    if not save_dir:
        print("No output directory selected. Exiting.")
        return

    pstopdf = check_pstopdf()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    server.bind((HOST, PORT))
    server.listen(5)

    print("=" * 45)
    print("        PYTHON PRINT SERVER")
    print("=" * 45)

    print(f"\nAddress         : {get_local_ip()}")
    print(f"Protocol        : HP Jetdirect - Socket")
    print(f"Printer port    : {PORT}")
    print(f"Saving files to : {save_dir}")
    print(f"PDF conversion  : {'Available' if pstopdf else 'Unavailable'}")

    print("\nWaiting for print jobs...")
    print("=" * 45)

    while True:

        conn, address = server.accept()

        with conn:
            addJobtoQueue(conn, address, pstopdf)
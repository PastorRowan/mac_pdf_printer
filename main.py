
import tkinter as tk
from tkinter import ttk, filedialog
import threading
import copy
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import subprocess
import os
import shutil
import socket
from typing import ClassVar

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "Unable to detect IP address"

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

@dataclass
class PrintJobData:

    type Id = int

    _current_id_lock: ClassVar[threading.RLock] = threading.RLock()
    _current_id: ClassVar[Id] = 0

    @classmethod
    def generateId(cls) -> Id:
        with cls._current_id_lock:
            cls._current_id += 1
            return cls._current_id

    inputPath: Path
    outputPath: Path
    created_at: datetime
    size: int
    data: bytes
    id: Id = field(default_factory=lambda: PrintJobData.generateId(), init=True)

type PrintJobDatas = dict[
    int,
    PrintJobData
]

class PrintJobDataQueue:

    def __init__(
        self,
        pstopdfPath: Path
    ) -> None:
        self._pstopdfPath: Path = pstopdfPath
        self._printJobDatas: PrintJobDatas = {}
        self._lock: threading.RLock = threading.RLock()
        self._condition = threading.Condition(self._lock)
        self._currentPrintJobId: int | None = None
        self._worker: threading.Thread = threading.Thread(
            target=self._printWorker,
            daemon=True
        )
        self._worker.start()

    """
    WARNING: method does not acquire dequeue lock, locking must be done by the calling function
    """
    def _getPrintJobDataById(
        self,
        printJobId: PrintJobData.Id
    ) -> PrintJobData | None:
        return self._printJobDatas.get(printJobId)

    def getPrintJobDataById(
        self,
        printJobId: PrintJobData.Id
    ) -> PrintJobData | None:
        with self._lock:
            return copy.deepcopy(self._getPrintJobDataById(printJobId))

    def _getPrintJobDatas(self) -> PrintJobDatas:
        return self._printJobDatas

    def getPrintJobDatas(self) -> PrintJobDatas:
        with self._lock:
            return copy.deepcopy(self._getPrintJobDatas())

    def _addPrintJobData(
        self,
        printJobData: PrintJobData
    ) -> bool:
        if printJobData.id in self._printJobDatas:
            return False
        self._printJobDatas[printJobData.id] = printJobData
        self._condition.notify()
        return True

    def addPrintJobData(
        self,
        printJobData: PrintJobData
    ) -> bool:
        try:
            with self._lock:
                return self._addPrintJobData(printJobData)
        except Exception as e:
            print(f"Failed to add printJob '{printJobData}' to DownloadQueue: ", e)
            return False

    def _doesPrintJobDataExist(
        self,
        printJobDataId: PrintJobData.Id
    ) -> bool:
        printJobData = self._getPrintJobDataById(printJobDataId)
        return printJobData is not None

    def doesPrintJobDataExist(
        self,
        printJobDataId: PrintJobData.Id
    ) -> bool:
        try:
            with self._lock:
                return self._doesPrintJobDataExist(printJobDataId)
        except Exception as e:
            print(f"Failed to check if printJob data with id '{printJobDataId}' exists in printJob data queue: ", e)
            return False

    def _removePrintJobDataById(
        self,
        printJobId: PrintJobData.Id
    ) -> bool:
        printJobData = self._printJobDatas.pop(printJobId, None)
        return printJobData is not None

    def removePrintJobDataById(
        self,
        printJobId: PrintJobData.Id
    ) -> bool:
        try:
            with self._lock:
                return self._removePrintJobDataById(printJobId)
        except Exception as e:
            print("Failed to remove printJob from DownloadQueue: ", e)
            return False

    def _removePrintJobDatasById(
        self,
        printJobIds: Iterable[PrintJobData.Id]
    ) -> None:
        for printJobId in printJobIds:
            self._removePrintJobDataById(printJobId)

    def removePrintJobDatasById(
        self,
        printJobIds: Iterable[PrintJobData.Id]
    ) -> None:
        try:
            with self._lock:
                self._removePrintJobDatasById(printJobIds)
        except Exception as e:
            print(f"Failed to remove printJobs with ids '{printJobIds}' from DownloadQueue: ", e)

    def _printWorker(self) -> None:

        while True:

            with self._condition:
                while not self._printJobDatas:
                    self._condition.wait()

            printJobData: PrintJobData | None = None
            printJobDataId: PrintJobData.Id = -1

            try:

                with self._lock:
                    printJobData = next(iter(self._printJobDatas.values()), None)
                    if printJobData is not None:
                        printJobDataId = printJobData.id
                        self._currentPrintJobId = printJobDataId
                    else:
                        raise Exception("printJobData is None because queue is empty")

                if (
                    printJobData is None
                ) or (
                    printJobDataId <= -1
                ):
                    print(f"Error: failed to get the 1st print job")
                    continue

                printJobData.inputPath.parent.mkdir(
                    parents=True,
                    exist_ok=True
                )

                printJobData.outputPath.parent.mkdir(
                    parents=True,
                    exist_ok=True
                )

                result = subprocess.run(
                    [
                        str(self._pstopdfPath),
                        str(printJobData.inputPath),
                        "-o",
                        str(printJobData.outputPath)
                    ],
                    capture_output=True,
                    text=True,
                    timeout=120
                )

                if result.returncode == 0 and os.path.exists(printJobData.outputPath):

                    print(f"PDF successfully created: {printJobData.outputPath}")
                    print(f"PDF size: {os.path.getsize(printJobData.outputPath)} bytes")

                else:

                    print("PDF conversion failed:")
                    print(result.stderr)

            except Exception as e:
                print("Failed to printJob media or printJob was cancelled: ", e)

            finally:
                if printJobData is not None:
                    with self._lock:
                        if self._currentPrintJobId == printJobData.id:
                            self._currentPrintJobId = None
                    self.removePrintJobDataById(printJobData.id)
                    printJobData.inputPath.unlink(missing_ok=True)

HOST = "0.0.0.0"
PORT = 9100

SCRIPT_DIR: Path = Path(__file__).parent
DEFAULT_PDF_DIR: Path = SCRIPT_DIR / "prints"

def main() -> None:

    DEFAULT_PDF_DIR.mkdir(parents=True, exist_ok=True)

    pstopdf_path = check_pstopdf()

    if pstopdf_path is None:
        print("WARNING: pstopdf was not found. PDF conversion unavailable.")

    printJobDataQueue: PrintJobDataQueue

    # Create the queue only when pstopdf is available.
    if pstopdf_path is not None:
        printJobDataQueue = PrintJobDataQueue(pstopdf_path)
    else:
        raise Exception("Error failed to create PrintJobDataQueue")

    root = tk.Tk()
    root.title("Mac Pdf Printer")

    root.geometry("700x500")
    root.resizable(True, True)

    style: ttk.Style = ttk.Style(root)
    style.theme_use("clam")

    selected_pdf_directory = tk.StringVar(
        master=root,
        value=str(DEFAULT_PDF_DIR)
    )

    main_frame: ttk.Frame = ttk.Frame(root, padding=20)
    main_frame.pack(fill="both", expand=True)

    titel_label: ttk.Label = ttk.Label(
        master=main_frame,
        text="Mac Pdf Printer"
    )
    titel_label.pack()

    selected_pdf_directory_label_title: ttk.Label = ttk.Label(
        master=main_frame,
        text="Selected pdf output directory:"
    )
    selected_pdf_directory_label_title.pack()
    selected_pdf_directory_label = ttk.Label(
        master=main_frame,
        textvariable=selected_pdf_directory
    )
    selected_pdf_directory_label.pack()

    def choose_pdf_directory():
        directory = filedialog.askdirectory(
            title="Choose PDF directory"
        )
        if directory:
            selected_pdf_directory.set(directory)

    choose_pdf_directory_button = ttk.Button(
        master=main_frame,
        text="Choose PDF directory",
        command=choose_pdf_directory
    )
    choose_pdf_directory_button.pack()

    print_job_data_views = ttk.Labelframe(
        master=main_frame,
        text="Print job queue"
    )
    print_job_data_views.pack()

    print_job_data_tree = ttk.Treeview(
        master=print_job_data_views,
        columns=(
            "id",
            "input",
            "output",
            "created",
            "size"
        ),
        show="headings"
    )

    print_job_data_tree.heading("id", text="ID")
    print_job_data_tree.heading("input", text="Input")
    print_job_data_tree.heading("output", text="Output")
    print_job_data_tree.heading("created", text="Created")
    print_job_data_tree.heading("size", text="Size")

    print_job_data_tree.column("id", width=50, anchor="center")
    print_job_data_tree.column("input", width=150)
    print_job_data_tree.column("output", width=150)
    print_job_data_tree.column("created", width=140)
    print_job_data_tree.column("size", width=80, anchor="e")

    scrollbar = ttk.Scrollbar(
        master=print_job_data_views,
        orient="vertical",
        command=print_job_data_tree.yview
    )

    print_job_data_tree.configure(
        yscrollcommand=scrollbar.set
    )

    print_job_data_tree.pack(
        side="left",
        fill="both",
        expand=True
    )

    scrollbar.pack(
        side="right",
        fill="y"
    )

    def updatePrintJobDataViews() -> None:
        printJobDatas = printJobDataQueue.getPrintJobDatas()
        existing_ids = set(print_job_data_tree.get_children())
        current_ids = {str(job.id) for job in printJobDatas.values()}
        # Remove jobs that no longer exist.
        for item_id in existing_ids - current_ids:
            print_job_data_tree.delete(item_id)
        # Insert new jobs or update existing jobs.
        for printJobData in printJobDatas.values():
            item_id = str(printJobData.id)
            values = (
                printJobData.id,
                printJobData.inputPath.name,
                printJobData.outputPath.name,
                printJobData.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                f"{printJobData.size:,} bytes"
            )
            if item_id in existing_ids:
                print_job_data_tree.item(
                    item_id,
                    values=values
                )
            else:
                print_job_data_tree.insert(
                    parent="",
                    index="end",
                    iid=item_id,
                    values=values
                )
        root.after(
            func=updatePrintJobDataViews,
            ms=750
        )

    root.after(
        func=updatePrintJobDataViews,
        ms=0
    )

    def _serverWorker() -> None:

        save_dir_str = selected_pdf_directory.get()

        save_dir: Path = Path(save_dir_str)

        save_dir.mkdir(parents=True, exist_ok=True)

        if not save_dir.is_dir():
            print("Invalid output directory.")
            return

        if not save_dir:
            print("No output directory selected. Exiting.")
            return

        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        server.bind((HOST, PORT))
        server.listen(5)

        print("=" * 45)
        print("        PYTHON PRINT SERVER")
        print("=" * 45)

        print(f"Address         : {get_local_ip()}")
        print(f"Protocol        : HP Jetdirect - Socket")
        print(f"Printer port    : {PORT}")
        print(f"PDF conversion  : {'Available' if pstopdf_path else 'Unavailable'}")

        print("\nWaiting for print jobs...")
        print("=" * 45)

        while True:

            conn, address = server.accept()

            with conn:

                print(f"\nPrint job received from {address}")

                data: bytes = b""

                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                if not data:
                    print("Received an empty print job.")
                    continue

                printJobId = PrintJobData.generateId()

                printJobData = PrintJobData(
                    inputPath=Path(SCRIPT_DIR / "temp" / f"print_{printJobId}.ps"),
                    outputPath=Path(Path(selected_pdf_directory_label.cget("text")) / f"print_{printJobId}.pdf"),
                    created_at=datetime.now(),
                    data=data
                )

                success: bool = printJobDataQueue.addPrintJobData(printJobData=printJobData)

                if success:
                    print(f"Successfully printed print job '{str(printJobData.id)}' from '{str(printJobData.inputPath)}' to '{printJobData.outputPath}'")
                else:
                    print(f"Failed printed print job '{str(printJobData.id)}' from '{str(printJobData.inputPath)}' to '{printJobData.outputPath}'")

    _serverThread = threading.Thread(
        target=_serverWorker
    )

    _serverThread.start()

    root.mainloop()

if __name__ == "__main__":
    main()

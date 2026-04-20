import os
import re
import threading
from typing import List, Tuple, Optional, Any

import customtkinter as ctk  # type: ignore
from tkinter import filedialog, messagebox
from PIL import Image

from pypdf import PdfReader, PdfWriter
from pdf2image import convert_from_path

# --- Constants ---
APP_TITLE = "PDF Reaper: Artisan Edition 🔪"
APP_GEOMETRY = "800x650"
APP_MIN_SIZE = (700, 550)

COLOR_THEME = "blue"
APPEARANCE_MODE = "dark"

COLOR_PRIMARY = "#1E90FF"
COLOR_SECONDARY = "#3B8EDC"
COLOR_SUCCESS = "#1A936F"
COLOR_WARNING = "#FFD700"
COLOR_ERROR = "#FF4500"
COLOR_TEXT_MUTED = "#A9A9A9"
COLOR_BG_DARK = "#2b2b2b"
COLOR_BUTTON_EXECUTE = "#E53935"
COLOR_BUTTON_EXECUTE_HOVER = "#C62828"

FONT_HEADER_LARGE = ("Roboto", 36, "bold")
FONT_HEADER_MEDIUM = ("Roboto", 16, "bold")
FONT_HEADER_SMALL = ("Roboto", 14)
FONT_BODY = ("Roboto", 12)
FONT_BODY_SMALL = ("Roboto", 11)


# --- Core Logic Functions ---

def parse_page_range(range_string: str, max_pages: int) -> Tuple[List[int], List[str]]:
    """
    Parses a page range string into a list of unique zero-indexed page numbers.

    Args:
        range_string (str): The input string (e.g., "1-3, 5").
        max_pages (int): The total number of pages in the document.

    Returns:
        Tuple[List[int], List[str]]: A tuple containing:
            - A sorted list of unique zero-indexed page numbers.
            - A list of warning messages encountered during parsing.
    """
    pages_to_extract = set()
    parts = re.split(r',\s*', range_string.strip())
    warnings = []

    for part in parts:
        part = part.strip()
        if not part:
            continue

        try:
            if '-' in part:
                start_str, end_str = part.split('-')
                start, end = int(start_str), int(end_str)

                if start > end:
                    warnings.append(f"Invalid range '{part}' (start > end).")
                    continue

                for page_num in range(start, end + 1):
                    if 1 <= page_num <= max_pages:
                        pages_to_extract.add(page_num - 1)  # Convert to 0-index
                    else:
                        warnings.append(
                            f"Page {page_num} in range '{part}' is out of bounds (max {max_pages} pages)."
                        )
            else:
                page_num = int(part)
                if 1 <= page_num <= max_pages:
                    pages_to_extract.add(page_num - 1)  # Convert to 0-index
                else:
                    warnings.append(f"Page {page_num} is out of bounds (max {max_pages} pages).")

        except ValueError:
            warnings.append(f"Invalid page number or format '{part}'.")
        except Exception as e:
            warnings.append(f"Unexpected error parsing '{part}': {e}.")

    return sorted([p for p in list(pages_to_extract) if p < max_pages]), warnings


def save_as_pdf_worker(
    input_pdf_path: str,
    pages_to_extract: List[int],
    output_path: str,
    progress_callback: Any
) -> Tuple[bool, Optional[str]]:
    """
    Worker function to save extracted pages as a new PDF.

    Args:
        input_pdf_path (str): Path to the source PDF.
        pages_to_extract (List[int]): List of zero-indexed page numbers.
        output_path (str): Destination path for the new PDF.
        progress_callback (callable): Function to report progress percentage.

    Returns:
        Tuple[bool, Optional[str]]: (Success status, Error message if any).
    """
    try:
        reader = PdfReader(input_pdf_path)
        writer = PdfWriter()
        
        total_pages = len(pages_to_extract)
        for i, index in enumerate(pages_to_extract):
            writer.add_page(reader.pages[index])
            if progress_callback:
                progress_callback((i + 1) / total_pages * 100)

        with open(output_path, "wb") as output_stream:
            writer.write(output_stream)

        return True, None
    except Exception as e:
        return False, f"Failed to save PDF: {e}"


def save_as_images_worker(
    input_pdf_path: str,
    pages_to_extract: List[int],
    output_dir: str,
    img_format: str,
    progress_callback: Any
) -> Tuple[bool, Any]:
    """
    Worker function to save extracted pages as individual image files.

    Args:
        input_pdf_path (str): Path to the source PDF.
        pages_to_extract (List[int]): List of zero-indexed page numbers.
        output_dir (str): Directory to save images.
        img_format (str): Image format ('jpg', 'png', etc.).
        progress_callback (callable): Function to report progress percentage.

    Returns:
        Tuple[bool, Any]: (Success status, Count of saved images or error message).
    """
    try:
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)

        # Convert entire PDF to images first (efficient for pdf2image)
        # Note: Ideally, for very large PDFs, we should only convert specific pages.
        # But convert_from_path processes the whole file or ranges. 
        # For simplicity in this artisan edition, we load it all or could optimize to use 'first_page'/'last_page'
        # if the library supports list of indices (it typically supports ranges).
        # We will keep the original logic but handle errors gracefully.
        
        images = convert_from_path(input_pdf_path, dpi=300)

        saved_count = 0
        total_pages = len(pages_to_extract)
        
        for i, page_index in enumerate(pages_to_extract):
            if page_index < len(images):
                img_pil = images[page_index]
                file_name = f"page_{page_index + 1:04d}.{img_format.lower()}"
                output_path = os.path.join(output_dir, file_name)
                img_pil.save(output_path, format=img_format.upper())
                saved_count += 1
            
            if progress_callback:
                progress_callback((i + 1) / total_pages * 100)

        return True, saved_count

    except Exception as e:
        error_msg = str(e).lower()
        if "unable to open image file" in error_msg or "not find poppler" in error_msg:
            return False, "Poppler is not installed or not in system PATH. Please install Poppler."
        return False, f"Failed to save images: {e}"


# --- GUI Application Class ---

class PDFReaperApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        
        self._setup_window()
        self._init_state()
        self._create_layout()
        
        # Initialize UI components
        self._create_header()
        self._create_main_content()
        self._create_status_bar()

    def _setup_window(self):
        """Configures the main window properties."""
        self.title(APP_TITLE)
        self.geometry(APP_GEOMETRY)
        self.minsize(*APP_MIN_SIZE)
        
        ctk.set_appearance_mode(APPEARANCE_MODE)
        ctk.set_default_color_theme(COLOR_THEME)

    def _init_state(self):
        """Initializes application state variables."""
        self.pdf_path = ctk.StringVar(value="")
        self.max_pages = 0
        self.output_format = ctk.StringVar(value=".pdf")
        self.reader = None  # PyPDF reader object

    def _create_layout(self):
        """Configures the grid layout for the main window."""
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)  # Main content area grows

    # --- UI Component Creation ---

    def _create_header(self):
        """Creates the top header section."""
        header_frame = ctk.CTkFrame(self, fg_color="transparent")
        header_frame.grid(row=0, column=0, pady=(20, 10), padx=30, sticky="ew")
        header_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header_frame, 
            text=APP_TITLE, 
            font=FONT_HEADER_LARGE, 
            text_color=COLOR_PRIMARY
        ).grid(row=0, column=0, sticky="w")
        
        ctk.CTkLabel(
            header_frame, 
            text="Extract pages, convert formats, with surgical precision.",
            font=FONT_HEADER_SMALL, 
            text_color=COLOR_TEXT_MUTED
        ).grid(row=1, column=0, sticky="w")

    def _create_main_content(self):
        """Creates the main tab view and its content."""
        main_content_frame = ctk.CTkFrame(self, fg_color="transparent")
        main_content_frame.grid(row=1, column=0, padx=30, pady=10, sticky="nsew")
        main_content_frame.grid_columnconfigure(0, weight=1)
        main_content_frame.grid_rowconfigure(0, weight=1)

        self.tab_view = ctk.CTkTabview(
            main_content_frame,
            segmented_button_fg_color=COLOR_SECONDARY,
            segmented_button_selected_color=COLOR_PRIMARY,
            segmented_button_selected_hover_color=COLOR_SECONDARY,
            corner_radius=10
        )
        self.tab_view.grid(row=0, column=0, sticky="nsew")

        # Create Tabs
        self.tab_extract = self.tab_view.add("📄 Extraction")
        self.tab_about = self.tab_view.add("💡 About")

        self._setup_extract_tab()
        self._setup_about_tab()

    def _create_status_bar(self):
        """Creates the bottom status bar."""
        status_frame = ctk.CTkFrame(self, fg_color="transparent")
        status_frame.grid(row=2, column=0, pady=(10, 20), padx=30, sticky="ew")
        status_frame.grid_columnconfigure(0, weight=1)

        self.status_label = ctk.CTkLabel(
            status_frame, 
            text="Status: Ready", 
            text_color=COLOR_SUCCESS, 
            font=FONT_BODY
        )
        self.status_label.grid(row=0, column=0, sticky="w")

        self.progress_bar = ctk.CTkProgressBar(status_frame, orientation="horizontal")
        self.progress_bar.set(0)
        self.progress_bar.grid(row=1, column=0, sticky="ew", pady=(5, 0))

        self.progress_label = ctk.CTkLabel(
            status_frame, 
            text="0%", 
            text_color=COLOR_TEXT_MUTED, 
            font=("Roboto", 10)
        )
        self.progress_label.grid(row=1, column=0, sticky="e", padx=(0, 5))

    def _setup_extract_tab(self):
        """Sets up the content for the Extraction tab."""
        tab = self.tab_extract
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(4, weight=1)

        self._create_pdf_selection_section(tab, row=0)
        self._create_page_range_section(tab, row=1)
        self._create_action_section(tab, row=2)

    def _create_pdf_selection_section(self, parent, row):
        frame = ctk.CTkFrame(parent, corner_radius=10, fg_color=COLOR_BG_DARK)
        frame.grid(row=row, column=0, padx=20, pady=15, sticky="ew")
        frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(frame, text="1. Select Source PDF", font=FONT_HEADER_MEDIUM).grid(
            row=0, column=0, columnspan=2, padx=15, pady=(10, 5), sticky="w"
        )

        self.btn_choose_file = ctk.CTkButton(
            frame, 
            text="📁 Choose File", 
            command=self.select_pdf,
            fg_color=COLOR_SECONDARY, 
            hover_color="#4395E0"
        )
        self.btn_choose_file.grid(row=1, column=0, padx=15, pady=(5, 10), sticky="w")

        self.pdf_path_display = ctk.CTkLabel(
            frame, 
            textvariable=self.pdf_path, 
            wraplength=450,
            font=FONT_BODY_SMALL, 
            text_color=COLOR_TEXT_MUTED
        )
        self.pdf_path_display.grid(row=1, column=1, padx=10, pady=(5, 10), sticky="ew")

        self.page_info_label = ctk.CTkLabel(frame, text="Total Pages: 0", font=FONT_BODY)
        self.page_info_label.grid(row=2, column=0, columnspan=2, padx=15, pady=(0, 10), sticky="w")

    def _create_page_range_section(self, parent, row):
        frame = ctk.CTkFrame(parent, corner_radius=10, fg_color=COLOR_BG_DARK)
        frame.grid(row=row, column=0, padx=20, pady=15, sticky="ew")
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(frame, text="2. Specify Pages to Extract", font=FONT_HEADER_MEDIUM).grid(
            row=0, column=0, padx=15, pady=(10, 5), sticky="w"
        )
        ctk.CTkLabel(
            frame, 
            text="Use formats like: 1, 3-5, 10-12 (pages are 1-indexed)",
            font=FONT_BODY_SMALL, 
            text_color=COLOR_TEXT_MUTED
        ).grid(row=1, column=0, padx=15, pady=(0, 5), sticky="w")

        self.range_input = ctk.CTkEntry(frame, placeholder_text="e.g., 1-5, 8, 10-12")
        self.range_input.grid(row=2, column=0, padx=15, pady=(0, 10), sticky="ew")

    def _create_action_section(self, parent, row):
        frame = ctk.CTkFrame(parent, corner_radius=10, fg_color=COLOR_BG_DARK)
        frame.grid(row=row, column=0, padx=20, pady=15, sticky="ew")
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame, 
            text="3. Choose Output Format & Execute", 
            font=FONT_HEADER_MEDIUM
        ).grid(row=0, column=0, padx=15, pady=(10, 5), sticky="w")

        self.format_menu = ctk.CTkSegmentedButton(
            frame, 
            values=[".pdf", ".jpg", ".png"],
            variable=self.output_format, 
            selected_color=COLOR_PRIMARY
        )
        self.format_menu.grid(row=1, column=0, padx=15, pady=(5, 15), sticky="ew")

        self.btn_execute = ctk.CTkButton(
            frame, 
            text="🔪 EXECUTE REAP", 
            command=self.start_extraction_thread,
            font=("Roboto", 20, "bold"), 
            height=50,
            fg_color=COLOR_BUTTON_EXECUTE, 
            hover_color=COLOR_BUTTON_EXECUTE_HOVER
        )
        self.btn_execute.grid(row=2, column=0, padx=15, pady=(0, 15), sticky="ew")

    def _setup_about_tab(self):
        """Sets up the content for the About tab."""
        tab = self.tab_about
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=1)

        about_text = """
        PDF Reaper: Artisan Edition 🔪
        
        This powerful utility allows you to precisely extract pages from PDF documents
        and convert them into new PDFs or high-quality image files (JPG/PNG).
        
        Features:
        - Select specific pages or page ranges (e.g., 1, 3-5, 10)
        - Output to a new PDF document
        - Convert selected pages to individual JPG or PNG image files
        - Modern, intuitive user interface
        
        Important Note for Image Conversion:
        For PDF to image conversion, this tool relies on 'Poppler' (a PDF rendering library)
        being installed on your system. Please ensure Poppler's 'bin' directory is added
        to your system's PATH environment variable for image conversion to function correctly.
        """

        textbox = ctk.CTkTextbox(
            tab, 
            corner_radius=10, 
            fg_color=COLOR_BG_DARK, 
            text_color="#E0E0E0",
            font=FONT_BODY, 
            wrap="word", 
            activate_scrollbars=True
        )
        textbox.grid(row=0, column=0, padx=20, pady=20, sticky="nsew")
        
        textbox.insert("end", about_text.strip())
        textbox.configure(state="disabled")

    # --- Logic & Event Handlers ---

    def update_progress_ui(self, percentage: float):
        """Updates the progress bar and label in the main thread."""
        if self.progress_bar and self.progress_label:
            self.progress_bar.set(percentage / 100)
            self.progress_label.configure(text=f"{int(percentage)}%")

    def show_status(self, message: str, color: str = COLOR_SUCCESS):
        """Updates the status label in the main thread."""
        self.status_label.configure(text=message, text_color=color)
        self.update_idletasks()

    def select_pdf(self):
        """Opens file dialog to select the input PDF and updates UI."""
        path = filedialog.askopenfilename(
            defaultextension=".pdf", 
            filetypes=[("PDF files", "*.pdf")]
        )
        if path:
            self.pdf_path.set(path)
            self.show_status(f"Selected: {os.path.basename(path)}", COLOR_SECONDARY)
            try:
                self.reader = PdfReader(path)
                self.max_pages = len(self.reader.pages)
                self.page_info_label.configure(text=f"Total Pages: {self.max_pages}")
            except Exception as e:
                self.show_status(f"ERROR reading PDF: {e}", COLOR_ERROR)
                self.reader = None
                self.max_pages = 0
        else:
            self.show_status("PDF selection cancelled.", COLOR_WARNING)

    def start_extraction_thread(self):
        """Starts the extraction process in a new thread."""
        if not self.reader:
            self.show_status("ERROR: Please select a valid PDF first!", COLOR_ERROR)
            return

        range_string = self.range_input.get()
        if not range_string.strip():
            self.show_status("ERROR: Page range cannot be empty!", COLOR_ERROR)
            return

        pages_to_extract, warnings = parse_page_range(range_string, self.max_pages)

        if warnings:
            messagebox.showwarning("Page Range Warnings", "\n".join(warnings))

        if not pages_to_extract:
            self.show_status("ERROR: No valid pages selected for extraction.", COLOR_ERROR)
            return

        self.show_status("Processing...", COLOR_WARNING)
        self.update_progress_ui(0)
        self.set_ui_state(False)

        threading.Thread(target=self._worker_thread, args=(pages_to_extract,)).start()

    def _worker_thread(self, pages_to_extract: List[int]):
        """The actual work performed in a separate thread."""
        output_format = self.output_format.get()
        result_success = False
        result_message = ""

        def progress_callback(percentage):
            self.after(0, self.update_progress_ui, percentage)

        if output_format == ".pdf":
            result_success, result_message = self._handle_pdf_export(
                pages_to_extract, progress_callback
            )
        else:
            result_success, result_message = self._handle_image_export(
                pages_to_extract, output_format, progress_callback
            )

        self.after(0, lambda: self.set_ui_state(True))
        self.after(0, self.update_progress_ui, 100 if result_success else 0)

    def _handle_pdf_export(self, pages_to_extract, progress_callback) -> Tuple[bool, str]:
        """Handles the logic for saving as PDF including the dialog."""
        initial_file = f"Reaped_{os.path.basename(self.pdf_path.get())}"
        output_path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF File", "*.pdf")],
            initialfile=initial_file
        )

        if not output_path:
            self.after(0, self.show_status, "PDF save canceled.", COLOR_WARNING)
            return False, "Canceled"

        self.after(0, self.show_status, f"Saving PDF to '{os.path.basename(output_path)}'...", COLOR_SECONDARY)
        
        success, error = save_as_pdf_worker(
            self.pdf_path.get(), pages_to_extract, output_path, progress_callback
        )

        if success:
            self.after(
                0, 
                self.show_status, 
                f"SUCCESS: PDF saved to {os.path.basename(output_path)}", 
                COLOR_SUCCESS
            )
            return True, "Success"
        else:
            self.after(0, self.show_status, f"PDF Save ERROR: {error}", COLOR_ERROR)
            return False, str(error)

    def _handle_image_export(self, pages_to_extract, output_format, progress_callback) -> Tuple[bool, str]:
        """Handles the logic for saving as Images including the dialog."""
        title = f"Select folder to save {len(pages_to_extract)} {output_format.strip('.')}"
        output_dir = filedialog.askdirectory(title=title)

        if not output_dir:
            self.after(0, self.show_status, "Image save canceled.", COLOR_WARNING)
            return False, "Canceled"

        self.after(
            0, 
            self.show_status, 
            f"Converting to {output_format.upper()} in '{os.path.basename(output_dir)}'...", 
            COLOR_SECONDARY
        )
        
        img_fmt_clean = output_format.strip('.')
        success, result = save_as_images_worker(
            self.pdf_path.get(), 
            pages_to_extract, 
            output_dir, 
            img_fmt_clean, 
            progress_callback
        )

        if success:
            msg = f"SUCCESS: {result} {img_fmt_clean} files created in {os.path.basename(output_dir)}"
            self.after(0, self.show_status, msg, COLOR_SUCCESS)
            return True, "Success"
        else:
            self.after(0, self.show_status, f"Image Save ERROR: {result}", COLOR_ERROR)
            return False, str(result)

    def set_ui_state(self, enabled: bool):
        """Enables/disables relevant UI elements during processing."""
        state = "normal" if enabled else "disabled"
        
        self.btn_choose_file.configure(state=state)
        self.range_input.configure(state=state)
        self.format_menu.configure(state=state)
        self.btn_execute.configure(state=state)
        self.tab_view._segmented_button.configure(state=state)
        
        if not enabled:
            self.tab_view.set("📄 Extraction")


# --- Run App ---
if __name__ == "__main__":
    app = PDFReaperApp()
    app.mainloop()

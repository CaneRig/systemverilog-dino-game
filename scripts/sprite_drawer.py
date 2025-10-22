import svimg
import sys
import math
from collections.abc import Callable
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
                             QPushButton, QLabel, QSpinBox, QDialog, QDialogButtonBox, QFileDialog,
                             QFormLayout, QGraphicsView, QGraphicsScene, QGraphicsRectItem,
                             QColorDialog, QToolButton, QButtonGroup, QSizePolicy, QMessageBox)
from PyQt5.QtCore import Qt, QPoint, QRectF, QSize
from PyQt5.QtGui import QPainter, QPen, QBrush, QColor, QPixmap, QPainterPath

class ColorPallete:
    def __init__(self, color_count: int):
        self.color_count = color_count
        self.colors = {}
        self.inv_colors = {}
        for color_id in range(color_count+1):
            if color_id == 0:
                cc = QColor(1, 1, 1, 0)
            else:
                c = 255 * (color_id-1) // color_count
                cc = QColor(c, c, c)
            self.colors[color_id] = cc
            self.inv_colors[cc.rgba()] = color_id

    def get_color(self, color_id: int) -> QColor:
        return self.colors[color_id]

    def get_color_id(self, color: QColor) -> int:
        rgba = color.rgba()
        if rgba not in self.inv_colors:
            print(f"ERROR: color {color} not found, replacing with transparent")
            return 0
        return self.inv_colors[rgba]

pallete = ColorPallete(3)

class ColorPickerWidget(QWidget):
    on_color_selected: Callable[[QColor], None]
    
    def __init__(self, parent=None, on_color_selected: Callable[[QColor], None] = None):
        super().__init__(parent)
        self.colors = list(range(1, pallete.color_count+1))
        self.selected_color_id = self.colors[0]
        self.setFixedSize(300, 150)
        self.on_color_selected = on_color_selected
        
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        # Draw color grid
        cell_size = 40
        margin = 10
        for i, color_id in enumerate(self.colors):
            row = i // 6
            col = i % 6
            x = margin + col * cell_size
            y = margin + row * cell_size
            
            # Draw color square
            color = pallete.get_color(color_id)
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(Qt.black, 1))
            painter.drawRect(x, y, cell_size - 5, cell_size - 5)
            
            # Draw selection indicator
            if color_id == self.selected_color_id:
                painter.setPen(QPen(Qt.white, 2))
                painter.drawRect(x - 2, y - 2, cell_size - 1, cell_size - 1)
                painter.setPen(QPen(Qt.black, 1))
                painter.drawRect(x - 3, y - 3, cell_size + 1, cell_size + 1)
    
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            # Calculate which color was clicked
            cell_size = 40
            margin = 10
            pos = event.pos()
            col = (pos.x() - margin) // cell_size
            row = (pos.y() - margin) // cell_size
            index = row * 6 + col
            
            if 0 <= index < len(self.colors):
                self.selected_color_id = self.colors[index]
                self.update()
                if self.on_color_selected:
                    self.on_color_selected(pallete.get_color(self.selected_color_id))


class NewCanvasDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Canvas")
        
        layout = QFormLayout(self)
        
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 999)
        self.width_spin.setValue(32)
        layout.addRow("Width:", self.width_spin)
        
        self.height_spin = QSpinBox()
        self.height_spin.setRange(1, 999)
        self.height_spin.setValue(32)
        layout.addRow("Height:", self.height_spin)
        
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        
    def get_size(self):
        return self.width_spin.value(), self.height_spin.value()


class PixelCanvas(QGraphicsView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = QGraphicsScene()
        self.setScene(self.scene)
        self.setRenderHint(QPainter.Antialiasing, False)
        
        # Canvas properties
        self.width = 32
        self.height = 32
        self.pixel_size = 20
        self.zoom_level = 1.0
        
        # Drawing state
        self.current_tool = "brush"
        self.current_color = pallete.get_color(1)  # Use first color from palette
        self.drawing = False
        self.last_pos = None
        
        # Panning state
        self.panning = False
        self.pan_start = QPoint()
        
        # Create pixel grid
        self.pixels = []
        self.create_grid()
        
        # Set up view
        self.setSceneRect(0, 0, self.width * self.pixel_size, self.height * self.pixel_size)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)
    
    def create_grid(self):
        self.scene.clear()
        self.pixels = []
        
        # Create checkerboard pattern for transparency
        checker_brush = self.create_checker_brush()
        
        for y in range(self.height):
            row = []
            for x in range(self.width):
                rect = QGraphicsRectItem(x * self.pixel_size, y * self.pixel_size, 
                                        self.pixel_size, self.pixel_size)
                rect.setPen(QPen(Qt.gray, 1))
                rect.setBrush(checker_brush)
                rect.setData(0, (x, y))  # Store position
                self.scene.addItem(rect)
                row.append(rect)
            self.pixels.append(row)
    
    def create_checker_brush(self):
        # Create a checkerboard pattern for transparency
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.white)
        painter = QPainter(pixmap)
        painter.fillRect(8, 0, 8, 8, Qt.lightGray)
        painter.fillRect(0, 8, 8, 8, Qt.lightGray)
        painter.end()
        return QBrush(pixmap)
    
    def set_tool(self, tool):
        self.current_tool = tool
    
    def set_color(self, color):
        self.current_color = color
    
    def set_canvas_size(self, width, height):
        self.width = width
        self.height = height
        self.create_grid()
        self.setSceneRect(0, 0, self.width * self.pixel_size, self.height * self.pixel_size)
    
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drawing = True
            pos = self.mapToScene(event.pos())
            self.draw_at_position(pos)
        elif event.button() == Qt.MiddleButton:
            self.panning = True
            self.pan_start = event.pos()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)
    
    def mouseMoveEvent(self, event):
        if self.drawing and event.buttons() & Qt.LeftButton:
            pos = self.mapToScene(event.pos())
            self.draw_at_position(pos)
        elif self.panning and event.buttons() & Qt.MiddleButton:
            # Handle panning
            delta = event.pos() - self.pan_start
            self.pan_start = event.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
        else:
            super().mouseMoveEvent(event)
    
    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drawing = False
            self.last_pos = None
        elif event.button() == Qt.MiddleButton:
            self.panning = False
            self.setCursor(Qt.ArrowCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)
    
    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            # Zoom with Ctrl+Wheel
            factor = 1.2 if event.angleDelta().y() > 0 else 1/1.2
            self.zoom_level *= factor
            self.scale(factor, factor)
            event.accept()
        else:
            super().wheelEvent(event)
    
    def draw_at_position(self, pos):
        x = int(pos.x() // self.pixel_size)
        y = int(pos.y() // self.pixel_size)
        
        if 0 <= x < self.width and 0 <= y < self.height:
            pixel = self.pixels[y][x]
            
            if self.current_tool == "brush":
                pixel.setBrush(QBrush(self.current_color))
            elif self.current_tool == "eraser":
                # Use checkerboard pattern for eraser (transparency)
                pixel.setBrush(self.create_checker_brush())
    
    def save_to_string(self) -> str:
        print("Pixel Art Data:")
        pixels = []
        for y in range(self.height):
            row = []
            for x in range(self.width):
                brush = self.pixels[y][x].brush()
                if brush.style() == Qt.TexturePattern:
                    # This is the checkerboard pattern (transparent)
                    row.append(0)
                else:
                    color = brush.color()
                    row.append(pallete.get_color_id(color))
            pixels.append(row)
        img = svimg.svimg(self.width, self.height, pallete.color_count, pixels)
        return svimg.save_svimg(img)
    
    def load_from_pixels(self, pixels: list[list[int]]):
        for x in range(len(pixels)):
            for y in range(len(pixels[x])):
                pixel = self.pixels[x][y]
                if pixels[x][y] == 0:
                    # Use checkerboard pattern for eraser (transparency)
                    pixel.setBrush(self.create_checker_brush())
                else:
                    pixel.setBrush(QBrush(pallete.get_color(pixels[x][y])))
                


class PixelArtEditor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.init_ui()
    
    def init_ui(self):
        self.setWindowTitle("Pixel Art Editor")
        self.setGeometry(100, 100, 800, 600)
        
        # Central widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # Main layout
        main_layout = QHBoxLayout(central_widget)
        
        # Left panel for tools
        left_panel = QWidget()
        left_panel.setFixedWidth(200)
        left_layout = QVBoxLayout(left_panel)
        
        # Tools
        tools_label = QLabel("Tools:")
        left_layout.addWidget(tools_label)
        
        # Tool buttons
        self.brush_btn = QPushButton("Brush")
        self.brush_btn.setCheckable(True)
        self.brush_btn.setChecked(True)
        self.brush_btn.clicked.connect(lambda: self.canvas.set_tool("brush"))
        left_layout.addWidget(self.brush_btn)
        
        self.eraser_btn = QPushButton("Eraser")
        self.eraser_btn.setCheckable(True)
        self.eraser_btn.clicked.connect(lambda: self.canvas.set_tool("eraser"))
        left_layout.addWidget(self.eraser_btn)
        
        # Button group for tools
        self.tool_group = QButtonGroup()
        self.tool_group.addButton(self.brush_btn)
        self.tool_group.addButton(self.eraser_btn)
        
        # Color picker
        color_label = QLabel("Colors:")
        left_layout.addWidget(color_label)
        
        self.color_picker = ColorPickerWidget(self, lambda x: self.color_selected(x))
        left_layout.addWidget(self.color_picker)
        
        # Action buttons
        self.new_btn = QPushButton("New Canvas")
        self.new_btn.clicked.connect(self.new_canvas)
        left_layout.addWidget(self.new_btn)
        
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.save_canvas)
        left_layout.addWidget(self.save_btn)

        self.open_btn = QPushButton("Open")
        self.open_btn.clicked.connect(self.load_canvas)
        left_layout.addWidget(self.open_btn)
        
        # Add stretch to push everything to the top
        left_layout.addStretch()
        
        # Canvas
        self.canvas = PixelCanvas()
        
        # Add to main layout
        main_layout.addWidget(left_panel)
        main_layout.addWidget(self.canvas)
    
    def color_selected(self, color):
        self.canvas.set_color(color)
    
    def new_canvas(self):
        dialog = NewCanvasDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            width, height = dialog.get_size()
            self.canvas.set_canvas_size(width, height)
    
    def save_canvas(self) -> bool:
        content = self.canvas.save_to_string()
        QFileDialog.saveFileContent(content.encode(), "image.svimg")
        return True
    
    def load_canvas(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open file', filter='*.svimg')
        if path != '':
            with open(path, 'r', encoding='utf-8') as f:
                img = svimg.load_svimg(f.read())

                global pallete
                pallete = ColorPallete(img.color_count)
    
                width, height = img.width, img.height
                self.canvas.set_canvas_size(width, height)

                self.canvas.load_from_pixels(img.pixels)
        
    
    def close_window(self):
        msg_box = QMessageBox()
        msg_box.setIcon(QMessageBox.Warning)  # Set the icon (e.g., Information, Warning, Critical, Question)
        msg_box.setText("Exit without saving?")
        msg_box.setInformativeText("Unsaved data will be lost.")
        msg_box.setWindowTitle("Alert")
        msg_box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel) # Add standard buttons
        msg_box.setDefaultButton(QMessageBox.Ok) # Set the default button

        # Execute the message box and get the user's response
        ret = msg_box.exec_()
        if ret == QMessageBox.StandardButton.Ok:
            self.close()
        elif ret == QMessageBox.StandardButton.Save:
            if self.save_image():
                self.close()
        elif ret == QMessageBox.StandardButton.Cancel:
            return


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PixelArtEditor()
    window.show()
    sys.exit(app.exec_())
enum AppWorkspace {
  projects,
  createDataset,
  editor,
  tools,
}

/// Mirrors EASY_LABEL bbox vs segmentation editor modes.
enum EditorAnnotationMode {
  bbox,
  segmentation,
}

enum EditorInteractionTool {
  sam,
  brush,
  drawBox,
  eraser,
}

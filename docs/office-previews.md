# Uploaded Office previews

After attaching a `.docx`, `.xlsx`, or `.pptx` file, choose **Preview** on its file
card. Word previews show headings, paragraphs, tables, and section breaks. Excel
previews show visible sheets and cell values. PowerPoint previews show visible
slides with titles, text, and tables. Use the preview selector to move between
sections, sheets, or slides.

**Download original** returns the bytes of the selected file while it is available
on the current page. Saved chats retain the bounded preview and the existing
extracted text. After reloading, use your source file to get the original bytes.

Preview processing uses the existing upload and expanded archive limits. It
omits hidden rows, columns, sheets, slides, notes, and Office content explicitly
marked hidden in supported structures. It ignores external targets and active
content. Formulas are never evaluated. The preview is a reading aid with explicit
limits on text, sections, rows, and columns. Existing text extraction for the
assistant has its own scope and can include content omitted by the preview.

Locked, legacy, and malformed files may require exporting an unlocked Open XML
copy. If preview processing fails after text extraction succeeds, the attachment
still provides its extracted text. Set `AIMATE_OFFICE_PREVIEWS_ENABLED=0` and
restart AiMate to disable previews while keeping document uploads available.

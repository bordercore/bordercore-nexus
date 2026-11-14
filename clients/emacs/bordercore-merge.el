;;; bordercore-merge.el --- Reviewed three-way document merges -*- lexical-binding: t; -*-

;;; Commentary:
;; Separate durable drafts preserve BASE/LOCAL/REMOTE.  Applying is local only;
;; the next ordinary push uses the captured remote revision.  A prepared journal
;; makes the two-file source/base transition recoverable after process failure.

;;; Code:
(require 'bordercore)
(require 'smerge-mode)
(declare-function markdown-mode "markdown-mode")
(declare-function gfm-mode "markdown-mode")
(defvar bordercore-merge-mode)
(defvar-local bordercore-merge--target nil)
(defvar-local bordercore-merge--directory nil)

(defun bordercore-merge--context ()
  (bordercore--parse
   (bordercore--read (expand-file-name "context.json" bordercore-merge--directory))))

(defun bordercore-merge--source (base local remote)
  "Combine BASE, LOCAL and REMOTE, leaving diff3 markers at overlaps."
  (cond ((equal local remote) local)
        ((equal local base) remote)
        ((equal remote base) local)
        (t
         (unless (executable-find "diff3") (user-error "Install GNU diffutils (diff3) to merge source"))
         (let ((directory (make-temp-file "bordercore-diff3-" t))
               (coding-system-for-read 'utf-8-unix)
               (coding-system-for-write 'utf-8-unix))
           (unwind-protect
               (progn
                 (cl-loop for label in '("BASE" "LOCAL" "REMOTE")
                          for source in (list base local remote)
                          do (bordercore--atomic-write (expand-file-name label directory) source))
                 (with-temp-buffer
                   (let ((result (call-process
                                  "diff3" nil (list t nil) nil "-m" "-A"
                                  "-L" "LOCAL" "-L" "BASE" "-L" "REMOTE" "--"
                                  (expand-file-name "LOCAL" directory)
                                  (expand-file-name "BASE" directory)
                                  (expand-file-name "REMOTE" directory))))
                     (unless (memq result '(0 1)) (user-error "diff3 failed; original copies are preserved"))
                     (buffer-string))))
             (delete-directory directory t))))))

(defun bordercore-merge--metadata (base local remote)
  "Merge metadata field by field; overlapping changes require explicit values."
  (cl-loop for key in bordercore--metadata-fields
           for b = (alist-get key base) for l = (alist-get key local) for r = (alist-get key remote)
           collect (cons key (cond ((equal l r) l) ((equal l b) r) ((equal r b) l)
                                   (t `((CONFLICT . ((base . ,b) (local . ,l) (remote . ,r)))))))))

(defun bordercore-merge--identity ()
  "Capture the source and metadata that this merge is allowed to replace."
  `((base . ,(alist-get 'base bordercore--state))
    (remote . ,(alist-get 'remote bordercore--state))
    (local . ,(bordercore--source)) (metadata . ,(bordercore--metadata))))

(defun bordercore-merge--visit (target directory file)
  (let* ((enable-local-variables nil) (enable-local-eval nil)
         (buffer (find-file-noselect (expand-file-name file directory))))
    (with-current-buffer buffer
      ;; Do not reset the mode or discard typing in an already-open draft.
      (unless bordercore-merge-mode
        (if (equal file "metadata.json")
            (progn (require 'js) (js-json-mode))
          (let* ((context (bordercore--parse (bordercore--read (expand-file-name "context.json" directory))))
                 (format (alist-get 'content_format (alist-get 'remote context))))
            (cond ((equal format "org") (require 'org) (org-mode))
                  ((require 'markdown-mode nil t) (if (fboundp 'gfm-mode) (gfm-mode) (markdown-mode)))
                  (t (text-mode))))
          (smerge-mode 1))
        (bordercore-merge-mode 1))
      (setq-local bordercore-merge--target target)
      (setq-local bordercore-merge--directory directory)
      (setq-local require-final-newline nil)
      (setq-local buffer-file-coding-system 'utf-8-unix)
      (let* ((context (bordercore-merge--context)) (remote (alist-get 'remote context)))
        (setq header-line-format
              (format "Review merge → r%s (%s) · C-c C-m metadata · C-c C-e Ediff · C-c C-c apply locally"
                      (alist-get 'revision remote) (alist-get 'content_format remote)))))
    (pop-to-buffer buffer)
    buffer))

;;;###autoload
(defun bordercore-resolve (&optional fresh)
  "Open a durable merge draft for this conflict; prefix FRESH starts a new draft.
Old drafts remain on disk.  No server request occurs until an explicit push."
  (interactive "P")
  (bordercore--assert-managed)
  (when (or bordercore--busy (alist-get 'inflight bordercore--state)
            (alist-get 'resolution bordercore--state))
    (user-error "Finish or recover the pending request/merge first"))
  (let* ((target (current-buffer)) (remote (alist-get 'remote bordercore--state))
         (root (file-name-directory bordercore--state-file))
         (session (alist-get 'merge bordercore--state)))
    (unless (alist-get 'revision remote) (user-error "Refresh to fetch a remote conflict snapshot first"))
    (if (and session (not fresh))
        (progn
          (unless (and (stringp session) (string-match-p "\\`merge-[[:alnum:]]+\\'" session))
            (user-error "Invalid merge journal; preserve files for recovery"))
          (bordercore-merge--visit target (expand-file-name session root) "source"))
      (let ((bordercore--inhibit-push t)) (save-buffer))
      (unless (verify-visited-file-modtime (current-buffer)) (user-error "Local source changed on disk; reopen first"))
      ;; Check the journal before creating a draft and again before publishing it.
      (bordercore--persist)
      (let* ((context (bordercore-merge--identity))
             (base (alist-get 'base context)) (local (alist-get 'local context))
             (same-format (equal (alist-get 'content_format base) (alist-get 'content_format remote)))
             (merged (if same-format
                         (bordercore-merge--source (alist-get 'content base) local (alist-get 'content remote))
                       ;; Different syntaxes cannot be line-merged.  Require the
                       ;; user to compose the final source in the remote format.
                       (concat "<<<<<<< LOCAL\n" local "\n||||||| BASE\n" (alist-get 'content base)
                               "\n=======\n" (alist-get 'content remote) "\n>>>>>>> REMOTE\n")))
             (directory (make-temp-file (expand-file-name "merge-" root) t)))
        (set-file-modes directory #o700)
        (bordercore--atomic-write (expand-file-name "context.json" directory) (bordercore--json context))
        (bordercore--atomic-write (expand-file-name "source" directory) merged)
        (bordercore--atomic-write
         (expand-file-name "metadata.json" directory)
         (with-temp-buffer
           (insert (bordercore--json (bordercore-merge--metadata base (alist-get 'metadata context) remote)))
           (json-pretty-print-buffer) (buffer-string)))
        (bordercore--put 'merge (file-name-nondirectory (directory-file-name directory)))
        (bordercore--persist)
        (bordercore-merge--visit target directory "source")))))

(defun bordercore-merge-metadata ()
  "Open explicit metadata choices for this merge."
  (interactive)
  (bordercore-merge--visit bordercore-merge--target bordercore-merge--directory "metadata.json"))

(defun bordercore-merge-source ()
  "Return to this merge's source draft."
  (interactive)
  (bordercore-merge--visit bordercore-merge--target bordercore-merge--directory "source"))

(defun bordercore-merge-compare ()
  "Compare LOCAL, REMOTE and editable merged source in Ediff.
The first two buffers are read-only; copy or edit changes into buffer C."
  (interactive)
  (require 'ediff)
  (let* ((context (bordercore-merge--context))
         (local (bordercore--snapshot-buffer "merge LOCAL" `((content . ,(alist-get 'local context)))))
         (remote (bordercore--snapshot-buffer "merge REMOTE" (alist-get 'remote context)))
         (draft (bordercore-merge--visit bordercore-merge--target bordercore-merge--directory "source")))
    (ediff-buffers3 local remote draft)))

(defun bordercore-merge--draft-text (directory file)
  "Save and read a draft FILE, refusing an external disk change."
  (let* ((path (expand-file-name file directory)) (buffer (find-buffer-visiting path)))
    (when buffer
      (with-current-buffer buffer
        (unless (verify-visited-file-modtime buffer) (user-error "Merge draft changed on disk; reopen it first"))
        (save-buffer)))
    (bordercore--read path)))

(defun bordercore-merge--assert-current (context directory)
  "Reject stale CONTEXT or DIRECTORY before replacing the managed source."
  (bordercore--assert-managed)
  (when (or bordercore--busy (alist-get 'resolution bordercore--state)
            (alist-get 'inflight bordercore--state)) (user-error "A request or merge is still pending"))
  (unless (and (equal directory (expand-file-name (or (alist-get 'merge bordercore--state) "")
                                                  (file-name-directory bordercore--state-file)))
               (equal context (bordercore-merge--identity))
               (equal (bordercore--read buffer-file-name) (alist-get 'local context))
               (not (buffer-modified-p)) (verify-visited-file-modtime (current-buffer)))
    (user-error "Source or server snapshot changed; keep this draft and start a fresh merge with C-u bordercore-resolve")))

(defun bordercore-merge-apply ()
  "Apply reviewed source and metadata locally, without uploading.
Reject unresolved conflicts and changes made to the original while reviewing."
  (interactive)
  (let* ((target bordercore-merge--target) (directory bordercore-merge--directory)
         (context (bordercore-merge--context))
         (source (bordercore-merge--draft-text directory "source"))
         (metadata (bordercore--parse (bordercore-merge--draft-text directory "metadata.json")))
         (remote (alist-get 'remote context)))
    (when (string-match-p "^\\(?:<<<<<<<\\||||||||\\|=======\\|>>>>>>>\\)\\(?:[ \t].*\\)?$" source)
      (user-error "Resolve all source conflict markers before applying"))
    (bordercore--validate-metadata metadata)
    (unless (buffer-live-p target) (user-error "Reopen the source and use bordercore-resolve to resume this draft"))
    (with-current-buffer target
      (bordercore-merge--assert-current context directory)
      (unless (or (equal (alist-get 'content_format (alist-get 'base context)) (alist-get 'content_format remote))
                  (yes-or-no-p (format "Source format changed. Is the merged source valid %s? "
                                       (alist-get 'content_format remote))))
        (user-error "Merge retained for format review"))
      ;; A format confirmation can run timers/process callbacks in its minibuffer.
      (bordercore-merge--assert-current context directory)
      ;; Persist the full transition BEFORE either file is replaced.  A restart
      ;; can finish it without guessing which version the source belongs to.
      (let ((old bordercore--state))
        (setq bordercore--state (copy-tree old t))
        (bordercore--put 'resolution `((before . ,(bordercore--source)) (content . ,source)
                                       (metadata . ,metadata) (remote . ,remote)))
        (condition-case err (bordercore--persist)
          (error (setq bordercore--state old) (signal (car err) (cdr err)))))
      (bordercore--finish-resolution))
    (pop-to-buffer target)
    (message "Bordercore: merge saved locally; review, then C-c b p to publish")))

(defun bordercore--finish-resolution ()
  "Finish a durably prepared local merge after apply or process restart."
  (bordercore--assert-managed)
  (let* ((transition (alist-get 'resolution bordercore--state))
         (source (alist-get 'content transition)) (before (alist-get 'before transition))
         (remote (bordercore--document (alist-get 'remote transition) (alist-get 'uuid bordercore--state)))
         (metadata (alist-get 'metadata transition))
         (disk (bordercore--read buffer-file-name)))
    (bordercore--validate-metadata metadata)
    (unless (and (stringp source) (stringp before) (not (buffer-modified-p))
                 (member disk (list before source)) (member (bordercore--source) (list before source)))
      (user-error "Source changed during interrupted merge; preserve source and journal for manual recovery"))
    (bordercore--persist)
    (bordercore--atomic-write buffer-file-name source)
    (save-restriction
      (widen)
      (let ((inhibit-modification-hooks t)) (erase-buffer) (insert source)))
    (set-buffer-modified-p nil) (set-visited-file-modtime)
    (let ((old bordercore--state))
      (setq bordercore--state (copy-tree old t))
      (bordercore--put 'base remote)
      (bordercore--put 'edits metadata)
      (bordercore--put 'remote nil)
      (bordercore--put 'merge nil)
      (bordercore--put 'resolution nil)
      (condition-case err (bordercore--persist)
        (error (setq bordercore--state old) (signal (car err) (cdr err)))))
    (bordercore--set-major-mode)))

(defvar bordercore-merge-mode-map
  (let ((map (make-sparse-keymap)))
    (define-key map (kbd "C-c C-c") #'bordercore-merge-apply)
    (define-key map (kbd "C-c C-m") #'bordercore-merge-metadata)
    (define-key map (kbd "C-c C-s") #'bordercore-merge-source)
    (define-key map (kbd "C-c C-e") #'bordercore-merge-compare)
    map))

(define-minor-mode bordercore-merge-mode
  "Review a durable merge draft.  Applying never uploads it."
  :lighter " BC:merge" :keymap bordercore-merge-mode-map)

(provide 'bordercore-merge)
;;; bordercore-merge.el ends here

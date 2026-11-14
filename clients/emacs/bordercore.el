;;; bordercore.el --- Durable revision-aware Bordercore editing -*- lexical-binding: t; -*-

;; Version: 0.1.0
;; Package-Requires: ((emacs "28.1"))
;; Keywords: files, outlines

;;; Commentary:
;; Load this file, then M-x bordercore-open.  C-x C-s saves the ordinary local
;; file before asynchronous synchronization.  Credentials come from auth-source;
;; they are never written to documents, journals, process arguments, or logs.
;; Conflicts stop writes; there is deliberately no force-save or token-only retry.
;; See README.md for setup, offline recovery, and the local demo.

;;; Code:
(require 'auth-source)
(require 'browse-url)
(require 'cl-lib)
(require 'json)
(require 'subr-x)
(require 'url-parse)
(require 'url-util)
(declare-function markdown-mode "markdown-mode")
(declare-function gfm-mode "markdown-mode")
(defconst bordercore--library-directory
  (file-name-directory (file-truename (or load-file-name buffer-file-name))))
(autoload 'bordercore-resolve
  (expand-file-name "bordercore-merge" bordercore--library-directory) nil t)
(declare-function bordercore--finish-resolution "bordercore-merge")

(defgroup bordercore nil "Edit revisioned Bordercore documents." :group 'files)
(defcustom bordercore-server-url "https://www.bordercore.com"
  "Server origin for newly opened documents.  Existing journals retain theirs."
  :type 'string)
(defcustom bordercore-directory (expand-file-name "bordercore/" user-emacs-directory)
  "Private cache containing ordinary source files and separate JSON journals."
  :type 'directory)
(defcustom bordercore-auto-push t
  "Whether saving a managed source file also attempts synchronization."
  :type 'boolean)
(defcustom bordercore-request-timeout 30
  "Maximum seconds for an asynchronous HTTP request." :type 'integer)
(defcustom bordercore-token-function #'bordercore-auth-source-token
  "Function of server origin returning an API token.
Do not embed tokens in source."
  :type 'function)
(defvar bordercore--transport #'bordercore--curl-request
  "Transport function (SERVER METHOD PATH PAYLOAD CALLBACK), replaceable in tests.")
(defconst bordercore--metadata-fields '(name date note importance is_note math_support tags))
(defconst bordercore--document-fields
  '(uuid revision content content_format name date note importance is_note math_support tags))
(defconst bordercore--uuid-regexp
  "\\`[0-9a-fA-F]\\{8\\}-[0-9a-fA-F]\\{4\\}-[0-9a-fA-F]\\{4\\}-[0-9a-fA-F]\\{4\\}-[0-9a-fA-F]\\{12\\}\\'")
(defvar-local bordercore--state nil)
(defvar-local bordercore--state-file nil)
(defvar-local bordercore--disk-state nil)
(defvar-local bordercore--busy nil)
(defvar-local bordercore--message nil)
(defvar bordercore--inhibit-push nil)
(defvar bordercore-mode)

(defun bordercore--get (key object) (alist-get key object))
(defun bordercore--put (key value) (setf (alist-get key bordercore--state) value))
(defun bordercore--json (value)
  (let ((json-false :false) (json-null nil)) (json-encode value)))
(defun bordercore--parse (text)
  (json-parse-string text :object-type 'alist :array-type 'array
                     :null-object nil :false-object :false))
(defun bordercore--read (file)
  (with-temp-buffer (insert-file-contents file) (buffer-string)))
(defun bordercore--source ()
  (save-restriction (widen) (buffer-substring-no-properties (point-min) (point-max))))

(defun bordercore--origin (server)
  "Validate SERVER, allowing plaintext HTTP only on loopback for local testing."
  (let* ((url (url-generic-parse-url server)) (scheme (url-type url))
         (host (downcase (or (url-host url) ""))) (path (url-filename url)))
    (unless (and (not (string-empty-p host)) (not (url-user url))
                 (not (url-password url)) (not (url-target url))
                 (member path '("" "/"))
                 (or (equal scheme "https")
                     (and (equal scheme "http") (member host '("localhost" "127.0.0.1" "[::1]" "::1")))))
      (user-error "Bordercore needs an HTTPS origin (HTTP is allowed only on loopback)"))
    (string-remove-suffix "/" server)))

(defun bordercore-auth-source-token (server)
  "Read SERVER's token from auth-source using login bordercore and its port."
  (let* ((url (url-generic-parse-url server))
         (entry (car (auth-source-search :host (url-host url)
                                         :port (number-to-string (url-port url))
                                         :user "bordercore" :require '(:secret) :max 1)))
         (secret (plist-get entry :secret)))
    (when (functionp secret) (setq secret (funcall secret)))
    (unless (and (stringp secret) (not (string-empty-p secret)))
      (user-error "No Bordercore token in auth-source for this server"))
    secret))

(defun bordercore--curl-quote (string)
  (concat "\"" (replace-regexp-in-string
                "[\\\"\n\r]" (lambda (s) (pcase s ("\n" "\\n") ("\r" "\\r") (_ (concat "\\" s))))
                string t t) "\""))

(defun bordercore--curl-request (server method path payload callback)
  "Asynchronously call CALLBACK with (HTTP-STATUS JSON ERROR).
No redirects or curlrc.  Credentials and JSON travel through stdin, not argv."
  (bordercore--origin server)
  (unless (string-prefix-p "/api/blobs/" path) (error "Invalid API path"))
  (let* ((token (let ((value (funcall bordercore-token-function server)))
                  (unless (and (stringp value) (not (string-empty-p value))
                               (not (string-match-p "[\r\n]" value)))
                    (error "Invalid API token"))
                  value))
         (output (generate-new-buffer " *bordercore-http*"))
         (errors (generate-new-buffer " *bordercore-http-errors*"))
         (config (concat "url = " (bordercore--curl-quote (concat server path)) "\n"
                         "request = " (bordercore--curl-quote method) "\n"
                         "header = " (bordercore--curl-quote (concat "Authorization: Token " token)) "\n"
                         "header = \"Content-Type: application/json\"\n"
                         (when payload (concat "data = " (bordercore--curl-quote (bordercore--json payload)) "\n"))))
         process)
    (condition-case err
        (progn
          (setq process
                (make-process
                 :name "bordercore-http" :buffer output :stderr errors :noquery t
                 :connection-type 'pipe :coding 'utf-8-unix
                 :command (list "curl" "-q" "--silent" "--show-error" "--proto" "=https,http"
                                "--max-time" (number-to-string bordercore-request-timeout)
                                "--connect-timeout" "10" "--max-filesize" "16777216"
                                "--write-out" "\n%{http_code}" "--config" "-")
                 :sentinel
                 (lambda (proc _event)
                   (when (memq (process-status proc) '(exit signal))
                     (let ((status 0) data failure)
                       (unwind-protect
                           (condition-case nil
                               (if (/= (process-exit-status proc) 0)
                                   (setq failure "Network request failed or timed out")
                                 (with-current-buffer output
                                   (goto-char (point-max))
                                   (unless (re-search-backward "\n\\([0-9]\\{3\\}\\)\\'" nil t)
                                     (error "Missing HTTP status"))
                                   (setq status (string-to-number (match-string 1)))
                                   (setq data (bordercore--parse (buffer-substring-no-properties (point-min) (match-beginning 0))))))
                             (error (setq failure "Response was not valid JSON")))
                         (kill-buffer output) (kill-buffer errors))
                       (funcall callback status data failure))))))
          (process-send-string process config)
          (process-send-eof process))
      (error
       (when (process-live-p process) (delete-process process))
       (when (buffer-live-p output) (kill-buffer output))
       (when (buffer-live-p errors) (kill-buffer errors))
       (signal (car err) (cdr err))))))

(defun bordercore--atomic-write (file text)
  "Atomically persist TEXT with private permissions and fsync before rename."
  (let ((temporary (make-temp-file (expand-file-name ".write-" (file-name-directory file))))
        (coding-system-for-write 'utf-8-unix) (write-region-inhibit-fsync nil))
    (unwind-protect
        (progn
          (set-file-modes temporary #o600)
          (write-region text nil temporary nil 'silent)
          (rename-file temporary file t))
      (when (file-exists-p temporary) (delete-file temporary)))))

(defun bordercore--persist ()
  "Write journal only if no other writer has changed it since we read it."
  (unless (equal bordercore--disk-state
                 (and (file-exists-p bordercore--state-file) (bordercore--read bordercore--state-file)))
    (user-error "Bordercore journal changed externally; reopen before syncing"))
  (let ((text (bordercore--json bordercore--state)))
    (bordercore--atomic-write bordercore--state-file text)
    (setq bordercore--disk-state text))
  (force-mode-line-update))

(defun bordercore--directory (server uuid)
  (unless (string-match-p bordercore--uuid-regexp uuid) (user-error "Invalid document UUID"))
  (expand-file-name (concat (secure-hash 'sha256 (bordercore--origin server)) "/" (downcase uuid) "/")
                    bordercore-directory))
(defun bordercore--path ()
  (format "/api/blobs/%s/" (bordercore--get 'uuid bordercore--state)))
(defun bordercore--document (data uuid)
  "Validate a revision-capable response and retain only document fields."
  (unless (and (listp data) (equal (bordercore--get 'uuid data) uuid)
               (integerp (bordercore--get 'revision data)) (> (bordercore--get 'revision data) 0)
               (stringp (bordercore--get 'content data))
               (member (bordercore--get 'content_format data) '("org" "markdown")))
    (user-error "Server response lacks valid source, format, UUID, or revision; sync stopped"))
  (cl-loop for key in bordercore--document-fields collect (cons key (bordercore--get key data))))
(defun bordercore--metadata ()
  (let ((base (bordercore--get 'base bordercore--state)) (edits (bordercore--get 'edits bordercore--state)))
    (cl-loop for key in bordercore--metadata-fields
             collect (cons key (if (assq key edits) (alist-get key edits) (alist-get key base))))))
(defun bordercore--pending-p ()
  (or (not (equal (bordercore--source) (bordercore--get 'content (bordercore--get 'base bordercore--state))))
      (cl-some (lambda (entry) (not (equal (cdr entry) (alist-get (car entry) (bordercore--get 'base bordercore--state)))))
               (bordercore--get 'edits bordercore--state))))
(defun bordercore--status ()
  (cond (bordercore--busy "syncing")
        ((bordercore--get 'resolution bordercore--state) "finish merge")
        ((bordercore--get 'remote bordercore--state) "conflict")
        ((bordercore--get 'inflight bordercore--state) "check outcome")
        ((buffer-modified-p) "unsaved")
        ((bordercore--pending-p) "saved/pending")
        (t "synced")))

(defun bordercore--assert-managed ()
  (unless (and bordercore-mode bordercore--state buffer-file-name
               (equal (expand-file-name buffer-file-name)
                      (expand-file-name (bordercore--get 'file bordercore--state)
                                        (file-name-directory bordercore--state-file))))
    (user-error "This is not the managed source file; reopen with bordercore-open"))
  (unless (equal (file-locked-p bordercore--state-file) t)
    (user-error "Document journal lock was lost; reopen before syncing")))

(defun bordercore--call (method path payload callback)
  (bordercore--assert-managed)
  (when (bordercore--get 'resolution bordercore--state)
    (user-error "Reopen the document to finish the saved merge before syncing"))
  (when bordercore--busy (user-error "A Bordercore request is already running"))
  (let ((target (current-buffer)))
    (setq bordercore--busy t bordercore--message nil)
    (force-mode-line-update)
    (condition-case err
        (funcall bordercore--transport (bordercore--get 'server bordercore--state) method path payload
                 (lambda (status data failure)
                   ;; A killed buffer leaves the journal intact for recovery.
                   (when (buffer-live-p target)
                     (with-current-buffer target
                       (setq bordercore--busy nil)
                       (condition-case callback-error
                           (progn
                             (bordercore--assert-managed)
                             (funcall callback status data failure))
                         (error (setq bordercore--message (error-message-string callback-error))))
                       (force-mode-line-update)
                       (message "Bordercore: %s%s" (bordercore--status)
                                (if bordercore--message (concat " — " bordercore--message) ""))))))
      (error
       (setq bordercore--busy nil bordercore--message (error-message-string err))
       (force-mode-line-update)
       (message "Bordercore: local file saved; %s" bordercore--message)))))

(defun bordercore--acknowledge (remote)
  "Accept REMOTE as the confirmed base, retaining edits made during the request."
  (let* ((old-format (alist-get 'content_format (alist-get 'base bordercore--state)))
         (journal (bordercore--get 'inflight bordercore--state))
         (submitted (bordercore--get 'metadata journal)) (desired (bordercore--metadata))
         (submitted-source (bordercore--get 'source journal))
         (remote-source-changed (or (not (equal submitted-source (alist-get 'content remote)))
                                    (not (equal old-format (alist-get 'content_format remote))))) edits)
    ;; A metadata-only write can be confirmed after a different editor changed
    ;; content.  Never rebase stale local text onto that newer server revision.
    (if (and remote-source-changed
             (or (buffer-modified-p) (not (equal (bordercore--source) submitted-source))
                 (not (verify-visited-file-modtime (current-buffer)))))
        (progn
          (bordercore--put 'remote remote)
          (bordercore--put 'inflight nil)
          (bordercore--persist))
      (when remote-source-changed
        (bordercore--atomic-write buffer-file-name (alist-get 'content remote))
        (let ((inhibit-modification-hooks t))
          (erase-buffer) (insert (alist-get 'content remote)))
        (set-buffer-modified-p nil)
        (set-visited-file-modtime))
      (dolist (key bordercore--metadata-fields)
	(when (and (not (equal (alist-get key desired) (alist-get key submitted)))
                   (not (equal (alist-get key desired) (alist-get key remote))))
          (push (cons key (alist-get key desired)) edits)))
      (bordercore--put 'base remote)
      (bordercore--put 'edits edits)
      (bordercore--put 'inflight nil)
      (bordercore--put 'remote nil)
      (bordercore--persist)
      (unless (equal old-format (alist-get 'content_format remote))
	(bordercore--set-major-mode)))))

(defun bordercore--payload-matches-p (payload remote)
  (cl-every (lambda (entry) (or (eq (car entry) 'expected_revision)
				(equal (cdr entry) (alist-get (car entry) remote)))) payload))

(defun bordercore--install-remote (remote)
  "Replace only a clean local copy; write source before updating the journal."
  (when (or (buffer-modified-p) (bordercore--pending-p)
            (not (verify-visited-file-modtime (current-buffer))))
    (user-error "Local edits appeared while refreshing; source was preserved"))
  (bordercore--atomic-write buffer-file-name (bordercore--get 'content remote))
  (let ((inhibit-modification-hooks t))
    (erase-buffer) (insert (bordercore--get 'content remote)))
  (set-buffer-modified-p nil)
  (set-visited-file-modtime)
  (bordercore--put 'base remote)
  (bordercore--put 'edits nil)
  (bordercore--put 'remote nil)
  (bordercore--persist)
  (bordercore--set-major-mode))

(defun bordercore--receive-remote (remote)
  "Resolve an uncertain outcome, refresh clean source, or retain a conflict."
  (let* ((journal (bordercore--get 'inflight bordercore--state))
         (base (bordercore--get 'base bordercore--state))
         (revision (bordercore--get 'revision remote)))
    (cond
     ((< revision (bordercore--get 'revision base))
      (user-error "Server revision moved backwards; source and journal preserved"))
     ((and journal (bordercore--payload-matches-p (bordercore--get 'payload journal) remote))
      (bordercore--acknowledge remote))
     ((equal remote base)
      (bordercore--put 'inflight nil)
      (bordercore--put 'remote nil)
      (bordercore--persist))
     ((and (not journal) (not (buffer-modified-p)) (not (bordercore--pending-p)))
      (bordercore--install-remote remote))
     (t
      (bordercore--put 'remote remote)
      (bordercore--put 'inflight nil)
      (bordercore--persist)
      (setq bordercore--message "Remote changes retained; C-c b s opens a reviewed merge")))))

;;;###autoload
(defun bordercore-refresh ()
  "Fetch current source without discarding local edits; reconcile lost responses."
  (interactive)
  (bordercore--call
   "GET" (bordercore--path) nil
   (lambda (status data failure)
     (if (and (= status 200) (not failure))
         (bordercore--receive-remote (bordercore--document data (bordercore--get 'uuid bordercore--state)))
       (setq bordercore--message
             (format "Refresh failed (%s); local work retained%s" status (if failure (concat ": " failure) "")))))))

;;;###autoload
(defun bordercore-push ()
  "Save locally and submit only changed fields against their original revision."
  (interactive)
  (bordercore--assert-managed)
  (when (bordercore--get 'resolution bordercore--state)
    (user-error "Reopen the document to finish the saved merge before syncing"))
  (when bordercore--busy (user-error "A Bordercore request is already running; newer edits remain local"))
  (let ((bordercore--inhibit-push t)) (save-buffer))
  (unless (verify-visited-file-modtime (current-buffer)) (user-error "Local file changed externally; reopen first"))
  (cond
   ((bordercore--get 'remote bordercore--state) (user-error "Conflict: use C-c b s to review a merge before pushing"))
   ((bordercore--get 'inflight bordercore--state) (bordercore-refresh))
   ((not (bordercore--pending-p)) (message "Bordercore: synced"))
   (t
    (let* ((base (bordercore--get 'base bordercore--state))
           (metadata (bordercore--metadata))
           (payload (list (cons 'expected_revision (bordercore--get 'revision base)))))
      (unless (equal (bordercore--source) (bordercore--get 'content base))
        (push (cons 'content (bordercore--source)) payload))
      (dolist (field metadata)
        (unless (equal (cdr field) (alist-get (car field) base)) (push field payload)))
      ;; Durable before transmission: a restart must check whether this landed.
      (bordercore--put 'inflight `((payload . ,payload) (metadata . ,metadata)
                                   (source . ,(bordercore--source))))
      (bordercore--persist)
      (bordercore--call
       "PATCH" (bordercore--path) payload
       (lambda (status data failure)
         (cond
          ((and (= status 200) (not failure))
           (let ((remote (bordercore--document data (bordercore--get 'uuid bordercore--state))))
             (unless (and (>= (alist-get 'revision remote) (alist-get 'expected_revision payload))
                          (bordercore--payload-matches-p payload remote))
               (user-error "Unexpected save result; refresh to check the outcome"))
             (bordercore--acknowledge remote)))
          ((= status 409)
           ;; Keep an explicit block even if the follow-up GET is unavailable.
           (bordercore--put 'inflight nil)
           (bordercore--put 'remote '((unavailable . t)))
           (bordercore--persist)
           (bordercore-refresh))
          ((and (>= status 400) (< status 500))
           (bordercore--put 'inflight nil)
           (bordercore--persist)
           (setq bordercore--message (format "Save rejected (%s); local work retained" status)))
          (t (setq bordercore--message "Save outcome unknown; refresh before retrying")))))))))

(defun bordercore--after-save ()
  (when (and bordercore-mode (not bordercore--inhibit-push))
    (condition-case err
        (progn
          (bordercore--assert-managed)
          (bordercore--persist)
          (when (and bordercore-auto-push (not bordercore--busy)
                     (not (bordercore--get 'remote bordercore--state)))
            (bordercore-push)))
      (error (setq bordercore--message (error-message-string err))
             (message "Bordercore: local save succeeded; %s" bordercore--message)))))

(defun bordercore--release-lock ()
  (when (and bordercore--state-file (equal (file-locked-p bordercore--state-file) t))
    (unlock-file bordercore--state-file)))

(defvar bordercore-mode-map
  (let ((map (make-sparse-keymap)))
    (define-key map (kbd "C-c b p") #'bordercore-push)
    (define-key map (kbd "C-c b r") #'bordercore-refresh)
    (define-key map (kbd "C-c b h") #'bordercore-history)
    (define-key map (kbd "C-c b b") #'bordercore-browse)
    (define-key map (kbd "C-c b m") #'bordercore-edit-metadata)
    (define-key map (kbd "C-c b c") #'bordercore-show-conflict)
    (define-key map (kbd "C-c b s") #'bordercore-resolve)
    map))

(define-minor-mode bordercore-mode
  "Revision-aware sync for an ordinary local source file.
C-x C-s saves locally first."
  :lighter (:eval (concat " BC:" (bordercore--status))) :keymap bordercore-mode-map
  (if bordercore-mode
      (progn
        (unless bordercore--state-file (setq bordercore-mode nil) (user-error "Use bordercore-open first"))
        (let ((owner (file-locked-p bordercore--state-file)))
          (when (stringp owner) (setq bordercore-mode nil) (user-error "Journal is locked by %s" owner)))
        (let ((create-lockfiles t)) (lock-file bordercore--state-file))
        (setq-local require-final-newline nil)
        (setq-local buffer-file-coding-system 'utf-8-unix)
        (add-hook 'after-save-hook #'bordercore--after-save nil t)
        (add-hook 'kill-buffer-hook #'bordercore--release-lock nil t))
    (remove-hook 'after-save-hook #'bordercore--after-save t)
    (remove-hook 'kill-buffer-hook #'bordercore--release-lock t)
    (bordercore--release-lock)))

(defun bordercore--set-major-mode ()
  "Use source format from the journal, without interpreting file-local code."
  (let ((state bordercore--state) (file bordercore--state-file) (disk bordercore--disk-state)
        (enable-local-variables nil) (enable-local-eval nil)
        (format (bordercore--get 'content_format (bordercore--get 'base bordercore--state))))
    (cond ((equal format "org") (require 'org) (org-mode))
          ((require 'markdown-mode nil t) (if (fboundp 'gfm-mode) (gfm-mode) (markdown-mode)))
          (t (text-mode)))
    (setq bordercore--state state bordercore--state-file file bordercore--disk-state disk)
    (bordercore-mode 1)))

(defun bordercore--managed-path-p (file)
  (and file (not (file-remote-p file))
       (file-in-directory-p (expand-file-name file) (expand-file-name bordercore-directory))))

(defun bordercore--safe-find-file (original file &rest args)
  "Disable file-local code for cached server source, including ordinary find-file."
  (if (bordercore--managed-path-p file)
      (let ((enable-local-variables nil) (enable-local-eval nil)) (apply original file args))
    (apply original file args)))

(defun bordercore--attach ()
  (when (and (not bordercore-mode) (bordercore--managed-path-p buffer-file-name))
    (let ((journal (expand-file-name "state.json" (file-name-directory buffer-file-name))))
      (when (file-readable-p journal)
        (let* ((raw (bordercore--read journal)) (state (bordercore--parse raw))
               (server (bordercore--get 'server state)) (uuid (bordercore--get 'uuid state)))
          (unless (and (= (or (bordercore--get 'schema state) 0) 1)
                       (member (bordercore--get 'file state) '("document.org" "document.md"))
                       (equal (expand-file-name buffer-file-name)
                              (expand-file-name (bordercore--get 'file state) (bordercore--directory server uuid))))
            (user-error "Invalid or relocated Bordercore journal; source is preserved"))
          (bordercore--document (bordercore--get 'base state) uuid)
          (setq bordercore--state state bordercore--state-file journal bordercore--disk-state raw)
          (bordercore--set-major-mode)
          (when (alist-get 'resolution bordercore--state)
            (require 'bordercore-merge (expand-file-name "bordercore-merge" bordercore--library-directory))
            (bordercore--finish-resolution)))))))

(defun bordercore--visit (file)
  (let ((enable-local-variables nil) (enable-local-eval nil))
    (let ((buffer (find-file-noselect file)))
      (with-current-buffer buffer (bordercore--attach))
      (pop-to-buffer buffer)
      buffer)))

;;;###autoload
(defun bordercore-open-uuid (uuid &optional server)
  "Open UUID's cached local file immediately, or fetch it from SERVER.
Reopening a cached file never silently refreshes or discards its pending edits."
  (interactive "sDocument UUID: ")
  (setq uuid (downcase uuid) server (bordercore--origin (or server bordercore-server-url)))
  (let* ((directory (bordercore--directory server uuid)) (journal (expand-file-name "state.json" directory)))
    (if (file-exists-p journal)
        (let ((state (bordercore--parse (bordercore--read journal))))
          (unless (member (alist-get 'file state) '("document.org" "document.md")) (user-error "Invalid journal"))
          (bordercore--visit (expand-file-name (alist-get 'file state) directory)))
      (funcall bordercore--transport
               server "GET" (format "/api/blobs/%s/?fields=%s" uuid
                                    (mapconcat #'symbol-name bordercore--document-fields ",")) nil
               (lambda (status data failure)
                 (if (or failure (/= status 200))
                     (message "Bordercore: cannot open document (%s); %s" status (or failure "request rejected"))
                   (condition-case err
                       (let* ((base (bordercore--document data uuid))
                              (name (if (equal (alist-get 'content_format base) "org") "document.org" "document.md"))
                              (file (expand-file-name name directory)))
                         (when (or (file-exists-p journal) (file-exists-p file))
                           (user-error "Local cache appeared during fetch; reopen it without overwriting"))
                         (make-directory (file-name-directory (directory-file-name directory)) t)
                         ;; Exclusive directory creation prevents racing first opens
                         ;; in separate Emacs processes from overwriting a cache.
                         (make-directory directory)
                         (set-file-modes directory #o700)
                         (bordercore--atomic-write file (alist-get 'content base))
                         (bordercore--atomic-write journal (bordercore--json
                                                            `((schema . 1) (server . ,server) (uuid . ,uuid)
                                                              (file . ,name) (base . ,base))))
                         (bordercore--visit file))
                     (error (message "Bordercore: %s" (error-message-string err))))))))))

(defun bordercore--search (query &optional offset origin)
  (let ((server (bordercore--origin (or origin bordercore-server-url))) (offset (or offset 0)))
    (funcall bordercore--transport server "GET"
             (format "/api/blobs/?search=%s&limit=50&offset=%s&ordering=-modified&fields=uuid,name"
                     (url-hexify-string query) offset) nil
             (lambda (status data failure)
               (if (or failure (/= status 200)) (message "Bordercore: search failed (%s)" status)
                 (let* ((choices (mapcar (lambda (row) (cons (format "%s  [%s]" (alist-get 'name row) (alist-get 'uuid row))
                                                             (alist-get 'uuid row))) (append (alist-get 'results data) nil)))
                        (more (alist-get 'next data))
                        (choice (completing-read "Document: " (append choices (when more '(("Next page…" . more)))) nil t)))
                   (if (equal choice "Next page…") (bordercore--search query (+ offset 50) server)
                     (when-let ((uuid (cdr (assoc choice choices)))) (bordercore-open-uuid uuid server)))))))))

;;;###autoload
(defun bordercore-open (&optional query)
  "Open by UUID, search server titles, or choose an offline cached document."
  (interactive)
  (if query (if (string-match-p bordercore--uuid-regexp query) (bordercore-open-uuid query) (bordercore--search query))
    (let* ((journals (and (file-directory-p bordercore-directory)
                          (directory-files-recursively bordercore-directory "\\`state\\.json\\'")))
           (choices (cl-loop for file in journals
                             for state = (condition-case nil (bordercore--parse (bordercore--read file)) (error nil))
                             when state collect (cons (format "%s  [%s] %s"
                                                              (alist-get 'name (alist-get 'base state)) (alist-get 'uuid state)
                                                              (alist-get 'server state)) state)))
           (answer (completing-read "Cached title, UUID, or server title search: " choices)))
      (if-let ((state (cdr (assoc answer choices))))
          (bordercore-open-uuid (alist-get 'uuid state) (alist-get 'server state))
        (bordercore-open answer)))))

(defun bordercore-browse ()
  "Open this document in Bordercore's browser view."
  (interactive) (bordercore--assert-managed)
  (browse-url (format "%s/blob/%s/" (alist-get 'server bordercore--state) (alist-get 'uuid bordercore--state))))

(defun bordercore--snapshot-buffer (label document)
  (let ((buffer (generate-new-buffer (format "*Bordercore %s*" label))))
    (with-current-buffer buffer
      (insert (or (alist-get 'content document) ""))
      (special-mode))
    buffer))

(defun bordercore-show-conflict ()
  "Compare BASE, current LOCAL, and captured REMOTE without changing any of them."
  (interactive) (bordercore--assert-managed)
  (let ((remote (alist-get 'remote bordercore--state)))
    (unless (alist-get 'revision remote) (user-error "Refresh first to fetch the remote conflict snapshot"))
    (require 'ediff)
    (let ((base-buffer (bordercore--snapshot-buffer "BASE" (alist-get 'base bordercore--state)))
          (local-buffer (bordercore--snapshot-buffer "LOCAL" `((content . ,(bordercore--source)))))
          (remote-buffer (bordercore--snapshot-buffer "REMOTE" remote))
          (metadata (generate-new-buffer "*Bordercore conflict metadata*")))
      (with-current-buffer metadata
        (insert "BASE\n" (bordercore--json (cl-remove 'content (alist-get 'base bordercore--state) :key #'car))
                "\n\nLOCAL METADATA\n" (bordercore--json (bordercore--metadata))
                "\n\nREMOTE\n" (bordercore--json (cl-remove 'content remote :key #'car)))
        (special-mode))
      (display-buffer metadata)
      (ediff-buffers3 base-buffer local-buffer remote-buffer))))

(defun bordercore-history (&optional compare offset)
  "Choose a historical snapshot.  With prefix COMPARE, compare it to local source."
  (interactive "P")
  (bordercore--call
   "GET" (format "%srevisions/?limit=50&offset=%s" (bordercore--path) (or offset 0)) nil
   (lambda (status data failure)
     (if (or failure (/= status 200)) (setq bordercore--message "History could not be loaded")
       (let* ((rows (append (alist-get 'results data) nil))
              (choices (mapcar (lambda (row) (cons (format "r%s %s %s" (alist-get 'revision row)
                                                           (alist-get 'created row) (alist-get 'summary row))
                                                   (alist-get 'revision row))) rows))
              (more (alist-get 'next data))
              (chosen (completing-read "Revision: " (append choices (when more '(("Next page…" . more)))) nil t)))
         (if (equal chosen "Next page…") (bordercore-history compare (+ (or offset 0) 50))
           (when-let ((revision (cdr (assoc chosen choices))))
             (bordercore--call
              "GET" (format "%srevisions/%s/" (bordercore--path) revision) nil
              (lambda (code snapshot error)
                (if (or error (/= code 200)) (setq bordercore--message "Snapshot could not be loaded")
                  (let ((historical (bordercore--snapshot-buffer (format "r%s" revision) (alist-get 'snapshot snapshot))))
                    (if compare
                        (progn (require 'ediff) (ediff-buffers historical (bordercore--snapshot-buffer "LOCAL" `((content . ,(bordercore--source))))))
                      (pop-to-buffer historical)))))))))))))

(defvar-local bordercore--metadata-target nil)
(defvar-local bordercore--metadata-base nil)
(defun bordercore-edit-metadata ()
  "Edit server metadata explicitly as JSON; Org title/tag keywords stay source."
  (interactive) (bordercore--assert-managed)
  (let* ((target (current-buffer))
         (name (format "*Bordercore metadata %s %s*" (alist-get 'server bordercore--state)
                       (alist-get 'uuid bordercore--state)))
         (existing (get-buffer name)) (data (bordercore--metadata)))
    (pop-to-buffer (or existing (get-buffer-create name)))
    (unless (and existing (buffer-modified-p))
      (erase-buffer) (insert (bordercore--json data)) (json-pretty-print-buffer)
      (setq-local bordercore--metadata-target target)
      (setq-local bordercore--metadata-base data)
      (set-buffer-modified-p nil)
      (local-set-key (kbd "C-c C-c") #'bordercore--save-metadata)
      (setq header-line-format "Edit metadata JSON · C-c C-c stages locally · push/save the document to sync"))))

(defun bordercore--validate-metadata (data)
  "Reject incomplete metadata or unresolved merge choices in DATA."
  (unless (and (listp data) (= (length data) (length bordercore--metadata-fields))
               (equal (sort (mapcar #'car data) #'string<) (sort (copy-sequence bordercore--metadata-fields) #'string<))
               (cl-every (lambda (key) (stringp (alist-get key data))) '(name date note))
               (integerp (alist-get 'importance data))
               (cl-every (lambda (key) (memq (alist-get key data) '(t :false))) '(is_note math_support))
               (vectorp (alist-get 'tags data)) (cl-every #'stringp (alist-get 'tags data)))
    (user-error "Keep the documented metadata keys and their JSON types")))

(defun bordercore--save-metadata ()
  (interactive)
  (let ((data (bordercore--parse (buffer-string))) (target bordercore--metadata-target)
        (original bordercore--metadata-base))
    (bordercore--validate-metadata data)
    (unless (buffer-live-p target) (user-error "Reopen the document first; metadata draft is retained"))
    (with-current-buffer target
      (bordercore--assert-managed)
      (let ((current (bordercore--metadata)))
        (dolist (key bordercore--metadata-fields)
          (if (equal (alist-get key data) (alist-get key original))
              (setf (alist-get key data) (alist-get key current))
            (when (and (not (equal (alist-get key current) (alist-get key original)))
                       (not (equal (alist-get key current) (alist-get key data))))
              (user-error "Metadata field %s changed while editing; draft retained for review" key)))))
      (bordercore--put 'edits data)
      (bordercore--persist))
    (set-buffer-modified-p nil)
    (quit-window)
    (pop-to-buffer target)
    (message "Bordercore: metadata staged locally; save or push to synchronize")))

;; Restore management offline on ordinary file visits.  Suppress file-local eval
;; before find-file processes locals, not in its later find-file-hook.
(advice-add 'find-file-noselect :around #'bordercore--safe-find-file)
(add-hook 'find-file-hook #'bordercore--attach)
(provide 'bordercore)
;;; bordercore.el ends here

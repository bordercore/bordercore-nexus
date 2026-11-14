;;; ghosttext-sandbox.el --- Isolated real atomic-chrome bridge -*- lexical-binding: t; -*-
(require 'json)
(require 'cl-lib)
(require 'atomic-chrome)
(require 'org)
(setq enable-local-variables nil enable-local-eval nil
      org-confirm-babel-evaluate t
      atomic-chrome-default-major-mode 'org-mode
      atomic-chrome-extension-type-list '(ghost-text)
      atomic-chrome-server-ghost-text-port (string-to-number (getenv "SANDBOX_GHOST_HTTP_PORT")))
(defvar sandbox-ghost-directory (getenv "SANDBOX_GHOST_DIRECTORY"))
(defvar sandbox-ghost-buffer nil)
(defvar sandbox-ghost-last-command nil)
(defun sandbox-ghost-write (name value)
  (let ((coding-system-for-write 'utf-8-unix))
    (write-region (json-encode value) nil (expand-file-name name sandbox-ghost-directory) nil 'silent)))
;; Only presentation and the package's hard-coded websocket port are adapted.
;; All buffer creation, Org mode selection, protocol and text updates are real.
(advice-add 'atomic-chrome-show-edit-buffer :override (lambda (&rest _) nil))
(advice-add 'atomic-chrome-httpd-send-response :override
            (lambda (process)
              (process-send-string
               process (concat "HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n"
                               (json-encode `((ProtocolVersion . 1)
                                              (WebSocketPort . ,(string-to-number (getenv "SANDBOX_GHOST_WS_PORT")))))))
              (process-send-eof process)))
(advice-add 'atomic-chrome-create-buffer :before
            (lambda (_socket url &rest _)
              ;; GhostText 26 sends host:port; older builds sent a full URL.
              (unless (or (equal url (substring (getenv "SANDBOX_GHOST_ORIGIN") 7))
                          (string-prefix-p (concat (getenv "SANDBOX_GHOST_ORIGIN") "/") url))
                (error "Refusing non-sandbox GhostText buffer"))))
(advice-add 'atomic-chrome-create-buffer :after
            (lambda (socket _url _title text)
              (setq sandbox-ghost-buffer (atomic-chrome-get-buffer-by-socket socket))
              (with-current-buffer sandbox-ghost-buffer
                (unless (eq major-mode 'org-mode) (error "Expected Org mode"))
                (sandbox-ghost-write "ghosttext-emacs.json"
                                     `((major_mode . ,(symbol-name major-mode))
                                       (initial_source_sha256 . ,(secure-hash 'sha256 text))))
                (goto-char (point-max))
                (insert "\n* GhostText Emacs edit\nWritten in isolated Emacs Org mode.\n")
                (atomic-chrome-send-buffer-text))))
(setq atomic-chrome-server-ghost-text
      (atomic-chrome-start-websocket-server (string-to-number (getenv "SANDBOX_GHOST_WS_PORT"))))
(atomic-chrome-start-httpd)
(sandbox-ghost-write "ghosttext-ready.json" '((ready . t)))
(run-at-time
 0.1 0.1
 (lambda ()
   (let ((file (expand-file-name "ghosttext-command.json" sandbox-ghost-directory)))
     (when (and sandbox-ghost-buffer (file-exists-p file))
       (let* ((json-object-type 'alist) (command (json-read-file file))
              (id (alist-get 'id command)))
         (unless (equal id sandbox-ghost-last-command)
           (setq sandbox-ghost-last-command id)
           (with-current-buffer sandbox-ghost-buffer
             (erase-buffer)
             (insert (alist-get 'text command))
             (atomic-chrome-send-buffer-text))))))))
(while t (accept-process-output nil 0.1))

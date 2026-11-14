;;; pilot-export.el --- Inert GFM export for migration review -*- lexical-binding: t; -*-
;; Only run inside the OS sandbox in pilot_export.py.  The explicitly selected
;; ox-gfm backend is trusted code; Org input is always inert document data.
(setq native-comp-enable-subr-trampolines nil native-comp-jit-compilation nil)
(require 'org)
(require 'cl-lib)
(load "/ox-gfm.el" nil t)

(defun bordercore-pilot-disabled (&rest _args)
  (error "Execution is disabled in pilot exports"))

(setq enable-local-variables nil enable-local-eval nil
      org-export-use-babel nil org-export-allow-bind-keywords nil
      org-confirm-babel-evaluate t org-export-with-broken-links 'mark
      org-export-with-toc nil org-export-with-section-numbers nil
      org-export-with-author nil org-export-with-date nil org-export-with-title nil
      org-export-with-properties nil
      org-export-headline-levels (string-to-number (or (getenv "PILOT_HEADLINE_LEVELS") "6"))
      org-mode-hook nil org-export-before-processing-hook nil
      org-export-before-parsing-hook nil)

(with-temp-buffer
  (let ((coding-system-for-read 'utf-8-unix)) (insert-file-contents "/input.org"))
  (cl-letf (((symbol-function 'org-file-contents) (lambda (&rest _args) nil))
            ((symbol-function 'org-export-expand-include-keyword) #'ignore)
            ((symbol-function 'org-macro-initialize-templates) #'ignore)
            ((symbol-function 'org-macro-replace-all) #'ignore)
            ((symbol-function 'org-link-expand-abbrev) #'identity)
            ((symbol-function 'org-babel-execute-src-block) #'bordercore-pilot-disabled)
            ((symbol-function 'org-babel-exp-process-buffer) #'bordercore-pilot-disabled)
            ((symbol-function 'call-process) #'bordercore-pilot-disabled)
            ((symbol-function 'call-process-region) #'bordercore-pilot-disabled)
            ((symbol-function 'start-process) #'bordercore-pilot-disabled)
            ((symbol-function 'make-process) #'bordercore-pilot-disabled)
            ((symbol-function 'make-network-process) #'bordercore-pilot-disabled))
    (org-mode)
    (princ (org-export-as 'gfm nil nil t))))

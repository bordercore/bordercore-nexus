;;; org-export.el --- Inert Org source to an HTML fragment -*- lexical-binding: t; -*-
;; Invoked only in the OS sandbox by document_rendering.py. Never visit the
;; source as a file: file/directory locals, startup hooks and personal init files
;; must not run. The sandbox is essential even with these export restrictions.
(setq native-comp-enable-subr-trampolines nil
      native-comp-jit-compilation nil)
(require 'org)
(require 'ox-html)
(require 'cl-lib)

(defun bordercore-disabled (&rest _args)
  (error "This operation is disabled in document rendering"))

(setq enable-local-variables nil
      enable-local-eval nil
      org-export-use-babel nil
      org-export-allow-bind-keywords nil
      org-confirm-babel-evaluate t
      org-html-htmlize-output-type nil
      org-export-with-broken-links 'mark
      org-export-with-toc nil
      org-export-with-section-numbers nil
      org-export-with-author nil
      org-export-with-date nil
      org-export-with-title nil
      org-export-with-properties nil
      org-export-headline-levels 6
      org-html-toplevel-hlevel 1
      org-html-head-include-default-style nil
      org-html-head-include-scripts nil
      org-html-validation-link nil
      org-html-preamble nil
      org-html-postamble nil
      org-mode-hook nil
      org-export-before-processing-hook nil
      org-export-before-parsing-hook nil)

(with-temp-buffer
  (insert-file-contents "/input.org")
  (cl-letf (((symbol-function 'org-file-contents) (lambda (&rest _args) nil))
            ((symbol-function 'org-export-expand-include-keyword) #'ignore)
            ((symbol-function 'org-macro-initialize-templates) #'ignore)
            ((symbol-function 'org-macro-replace-all) #'ignore)
            ((symbol-function 'org-link-expand-abbrev) #'identity)
            ((symbol-function 'org-babel-execute-src-block) #'bordercore-disabled)
            ((symbol-function 'org-babel-exp-process-buffer) #'bordercore-disabled)
            ((symbol-function 'call-process) #'bordercore-disabled)
            ((symbol-function 'call-process-region) #'bordercore-disabled)
            ((symbol-function 'start-process) #'bordercore-disabled)
            ((symbol-function 'make-process) #'bordercore-disabled)
            ((symbol-function 'make-network-process) #'bordercore-disabled))
    (org-mode)
    (princ (org-export-as 'html nil nil t))))

{{ fullname | escape | underline }}

{% if modules %}
{# Package page: render the package docstring and list submodules, but do not
   document members here. A package __init__ mostly re-exports names that are
   already documented under their defining submodule, so documenting them again
   would create duplicate cross-reference targets (e.g. animprod_core.Plan vs
   animprod_core.plan.Plan). #}
.. automodule:: {{ fullname }}
   :no-members:

   .. rubric:: Modules

   .. autosummary::
      :toctree:
      :recursive:
   {% for item in modules %}
      {{ item }}
   {%- endfor %}
{% else %}
.. automodule:: {{ fullname }}
   :members:
   :undoc-members:
   :show-inheritance:
{% endif %}

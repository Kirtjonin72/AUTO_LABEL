import 'package:autolabel/core/editor_theme.dart';

import 'package:autolabel/providers/app_state_provider.dart';

import 'package:flutter/material.dart';

import 'package:provider/provider.dart';



class MiningContactField extends StatefulWidget {

  const MiningContactField({super.key, required this.enabled});



  final bool enabled;



  @override

  State<MiningContactField> createState() => _MiningContactFieldState();

}



class _MiningContactFieldState extends State<MiningContactField> {

  late final TextEditingController _controller;

  final _focusNode = FocusNode();

  String? _errorText;

  bool _saving = false;



  @override

  void initState() {

    super.initState();

    _controller = TextEditingController();

  }



  @override

  void didChangeDependencies() {

    super.didChangeDependencies();

    _syncController(context.read<AppStateProvider>());

  }



  @override

  void dispose() {

    _focusNode.dispose();

    _controller.dispose();

    super.dispose();

  }



  void _syncController(AppStateProvider state) {

    if (_focusNode.hasFocus) {

      return;

    }

    final email = state.miningContactEmail;

    if (_controller.text != email) {

      _controller.text = email;

    }

  }



  Future<void> _save(AppStateProvider state) async {

    final email = _controller.text.trim();

    if (email.isEmpty) {

      setState(() => _errorText = 'Contact email is required');

      return;

    }

    setState(() {

      _saving = true;

      _errorText = null;

    });

    final error = await state.saveMiningContact(email);

    if (!mounted) {

      return;

    }

    setState(() {

      _saving = false;

      _errorText = error;

    });

  }



  @override

  Widget build(BuildContext context) {

    final state = context.watch<AppStateProvider>();

    _syncController(state);



    return Column(

      crossAxisAlignment: CrossAxisAlignment.stretch,

      children: [

        TextField(

          controller: _controller,

          focusNode: _focusNode,

          enabled: widget.enabled && !_saving,

          keyboardType: TextInputType.emailAddress,
          enableSuggestions: false,
          autocorrect: false,
          decoration: InputDecoration(

            labelText: 'Contact email',

            hintText: 'you@example.com',

            helperText:

                'Required for Wikimedia Commons. Sent in the HTTP User-Agent '

                'so Wikimedia can contact you about automated access. Limits '

                'apply to your internet connection, not a shared API key.',

            helperMaxLines: 4,

            errorText: _errorText,

            border: const OutlineInputBorder(),

            suffixIcon: _saving

                ? const Padding(

                    padding: EdgeInsets.all(12),

                    child: SizedBox(

                      width: 18,

                      height: 18,

                      child: CircularProgressIndicator(strokeWidth: 2),

                    ),

                  )

                : IconButton(

                    tooltip: 'Save email',

                    onPressed: widget.enabled && !_saving

                        ? () => _save(state)

                        : null,

                    icon: const Icon(Icons.check),

                  ),

          ),

          onSubmitted: widget.enabled && !_saving ? (_) => _save(state) : null,

        ),

        if (!state.miningContactConfigured) ...[

          const SizedBox(height: 8),

          Text(

            'Save your email before downloading from the web.',

            style: EditorTheme.uiText(

              color: EditorTheme.eraserAccent,

              fontSize: 13,

            ),

          ),

        ],

      ],

    );

  }

}



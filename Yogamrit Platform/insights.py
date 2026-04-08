def insights(prev_text):
    dos = {
        'Hasta Uttanasan': "Do's:\n1) Keep your feet together or hip-width apart for balance.\n2) Stretch your arms fully overhead with palms facing each other.\n3) Engage your core muscles to support your lower back.\n4) Look upward, extending your neck gently.",
        'Panchim Uttanasan': "\n1) Sit with your legs extended straight ahead and feet together.\n2) Keep your spine long, reaching forward with your torso.\n3) Engage your legs and flex your feet to deepen the stretch.\n4) Breathe deeply while stretching and hold the position.",
        'Vrikshasana': "\n1) Place your foot on the inner thigh or calf of the opposite leg (never the knee).\n2) Engage your core to maintain balance.\n3) Focus on a fixed point in front of you to help with stability.\n4) Keep your chest open and your arms either raised or in prayer position.",
        'Vajrasana': "\n1) Sit on your heels with your knees close together.\n2) Keep your back straight, with your hands resting on your knees.\n3) Relax your body and breathe deeply.\n4) This pose can be done after meals to aid digestion.",
        'Taadasana': "\n1) Stand tall with feet together, engaging your legs and lifting your chest.\n2) Extend your arms upward, with palms facing each other or palms together.\n3) Reach upward through your fingertips and elongate your spine.\n4) Breathe deeply, maintaining a steady posture.",
        'Padmasana': "\n1) Sit with your legs crossed, placing each foot on the opposite thigh.\n2) Keep your back straight and your shoulders relaxed.\n3) Place your hands on your knees in a mudra (such as Gyan or Chin mudra).\n4) Focus on your breath and meditation.",
        'Bhujangasana': "\n1) Lie on your stomach with your legs extended and feet hip-width apart.\n2) Place your hands under your shoulders, elbows tucked in.\n3) Inhale and lift your chest off the floor using your back muscles, not just your arms.\n4) Look forward or slightly upward, extending through the spine."
    }
    
    donts = {
        'Hasta Uttanasan': "\n1) Don’t arch your lower back excessively; avoid overextending the spine.\n2) Avoid straining your shoulders; keep them relaxed.\n3) Don’t hold your breath while performing the pose.\n4) Don’t lock your knees; keep them slightly soft.\n",
        'Panchim Uttanasan': "\n1) Don’t collapse your back; maintain length in your spine.\n2) Avoid rounding your back too much, especially if you’re new to the asana.\n3) Don’t force yourself into a deep bend if you're not flexible.\n4) Don’t lock your knees; keep them straight but not stiff.",
        'Vrikshasana': "\n1) Don’t let your lifted foot rest on your knee; this can strain the joint.\n2) Avoid swaying or losing balance—keep your body steady.\n3) Don’t arch your back; keep your spine straight.\n4) Don’t hold your breath—ensure you are breathing steadily.",
        'Vajrasana': "\n1) Don’t force your knees to touch the ground; keep them comfortable.\n2) Avoid sitting with your back hunched; maintain an upright posture.\n3) Don’t keep your feet turned out; ensure they are facing downward.\n4) Don’t strain your hips or knees.",
        'Taadasana': "\n1) Don’t lock your knees; keep them slightly soft.\n2) Avoid arching your back or thrusting your ribs forward.\n3) Don’t allow your shoulders to creep up toward your ears.\n4) Don’t hold your breath; focus on steady breathing.",
        'Padmasana': "\n1) Don’t force your knees to the floor if you’re not flexible; use props if necessary.\n2) Avoid rounding your back or slouching.\n3) Don’t place your feet on your knees—aim for a position where they rest gently.\n4) Don’t practice this pose if you have knee or hip injuries.",
        'Bhujangasana': "\n1) Don’t overstrain your lower back; engage your core to protect it.\n2) Avoid pushing your hands too much into the floor; use your back muscles.\n3) Don’t let your elbows flare out to the sides.\n4) Don’t practice this pose if you have a neck injury."
    }
    
    if prev_text in dos:
        do_text = dos[prev_text]
        dont_text = donts[prev_text]
        return do_text, dont_text
    else:
        return "No info available."

        

/* Urdu (ur, right to left) and Roman Urdu (roman). t("key", {n: 3}) fills {n}. */
(function () {
  const S = {
    roman: {
      app: "CODShield", lang_switch: "اردو", loading: "Load ho raha hai…", retry: "Dobara koshish",
      network: "Internet ka masla. Dobara koshish karein.", saved: "Save ho gaya", copied: "Copy ho gaya",
      error: "Kuch ghalat ho gaya. Dobara koshish karein.", cancel: "Rehne dein", back: "Wapas", save: "Save karein",
      yes: "Haan", no: "Nahi", optional: "(zaroori nahi)", rs: "Rs",
      // auth
      signup_title: "Apni dukaan 1 minute mein banayein", signup_sub: "Card ya fees nahi. Pehle 30 bheje gaye orders har mahine muft.",
      shop_name: "Dukaan ka naam", phone: "Aap ka mobile number", pin: "PIN (4 se 8 hindsay)",
      pin_hint: "Yeh PIN login ke liye hai. Kisi ko na batayein.", signup_btn: "Dukaan banayein",
      have_account: "Pehle se account hai?", login_link: "Login karein", login_title: "Login",
      login_btn: "Login karein", no_account: "Account nahi hai?", signup_link: "Nayi dukaan banayein",
      e_phone_invalid: "Pakistani mobile number likhein, jaise 0300 1234567", e_pin_invalid: "PIN sirf 4 se 8 hindsay ka ho",
      e_phone_taken: "Is number par pehle se dukaan hai. Login karein.", e_wrong_login: "Number ya PIN ghalat hai",
      e_locked: "Bohat ghalat koshishain. 15 minute baad dobara koshish karein.", e_too_many_requests: "Bohat zyada koshishain. Thori dair baad.",
      // nav
      nav_orders: "Orders", nav_products: "Maal", nav_links: "Link", nav_more: "Mazeed",
      // onboarding
      start_title: "Shuru karne ke 3 qadam", step_products: "Apna maal add karein", step_share: "Apna shop link share karein",
      step_first: "Pehla order lein", do_it: "Karein",
      // orders
      orders_title: "Aaj ke orders", today_n: "Aaj {n} naye", new_order: "+ Naya order",
      v_todo: "Kaam baqi", v_shipped: "Raste mein", v_done: "Mukammal", v_all: "Sab",
      ship_all: "Sab tayyar orders bhejein ({n})", empty_todo: "Koi kaam baqi nahi. Shabash!",
      empty_other: "Yahan abhi koi order nahi.", waiting_n: "{n} orders customer ki tasdeeq ke intezar mein",
      s_created: "Check ho raha hai", s_scoring: "Check ho raha hai", s_awaiting_confirmation: "Tasdeeq ka intezar",
      s_needs_human: "Aap faisla karein", s_cleared: "Bhejne ke liye tayyar", s_confirmed: "Customer ne haan ki — tayyar",
      s_cancelled: "Cancel", s_dispatched: "Raste mein", s_delivered: "Pohanch gaya", s_refused: "Customer ne inkaar kiya",
      s_returned: "Wapas aa gaya",
      r_low: "Kam khatra", r_medium: "Darmiyana khatra", r_high: "Zyada khatra", why: "Kyun?",
      src_shop_link: "Shop link", src_chat_link: "AI chat", src_paste: "Chat paste", src_manual: "Khud likha", src_whatsapp: "Purana demo",
      a_send_link: "WhatsApp par tasdeeq bhejein", a_resend: "Tasdeeq dobara bhejein", a_confirmed: "Customer ne haan kar di",
      a_cancel: "Order cancel karein", a_ship: "Ship karein", a_delivered: "Pohanch gaya", a_returned: "Wapas aa gaya",
      a_refused: "Inkaar kiya", a_call: "Call", a_whatsapp: "WhatsApp", a_details: "Tafseel",
      link_sent: "Link bheja", link_opened: "Customer ne link khola", link_not_sent: "Link abhi nahi bheja",
      ago_min: "{n} minute pehle", ago_hr: "{n} ghante pehle", ago_day: "{n} din pehle",
      confirm_cancel: "Yeh order cancel karein? Stock wapas jama ho jayega.",
      ship_title: "Order bhejein", ship_manual_help: "Apne courier se book karein, phir yahan Ship dabayein. Courier ka naam aur tracking number likhna zaroori nahi.",
      courier_name: "Courier ka naam", tracking_no: "Tracking number", ship_now: "Ship karein",
      ship_cost_free: "Is mahine {n} muft orders baqi", ship_cost_paid: "Is order ke Rs {n} lagenge", ship_cost_capped: "Is mahine ki had poori — mazeed koi charge nahi",
      // order detail
      customer: "Customer", address: "Pata", items: "Cheezein", total: "Kul", risk: "Khatra", history: "Tareekh",
      courier: "Courier", tracking: "Tracking", source: "Kahan se aaya", cod: "Cash on delivery",
      address_flags: "Pate mein kami", f_missing_house_number: "Ghar number nahi", f_missing_city: "Shehar nahi",
      f_landmark_only: "Sirf nishani, poora pata nahi", f_too_short: "Pata bohat chhota", f_digits_only: "Sirf number", f_gibberish: "Pata samajh nahi aaya",
      // new order
      new_title: "Naya order", tab_paste: "Chat paste karein", tab_manual: "Khud likhein",
      paste_help: "Customer ki WhatsApp ya Instagram chat yahan paste karein. Hum naam, number, pata aur cheezein nikaal denge. Aap check kar ke order banayein.",
      paste_ph: "Chat yahan paste karein…", read_chat: "Chat parhein", reading: "Parh rahe hain…",
      check_these: "Yeh check karein: {list}", m_customer_name: "naam", m_phone: "number", m_address: "pata", m_items: "cheezein",
      c_name: "Customer ka naam", c_phone: "Customer ka mobile number", c_address: "Poora pata (ghar, gali, ilaqa, shehar)",
      add_item: "+ Aur cheez", pick_product: "Cheez chunein", create_order: "Order banayein", created: "Order ban gaya",
      need_products: "Pehle apna maal add karein.", e_out_of_stock: "Stock kam hai: {list}", e_name_required: "Customer ka naam likhein",
      e_address_required: "Poora pata likhein", e_qty_limit: "Ek cheez ke 20 se zyada nahi", e_no_items: "Kam az kam ek cheez chunein",
      e_unknown_product: "Yeh cheez ab dukaan mein nahi", e_price_changed: "Qeemat badal gayi. Nayi qeemat dekh kar dobara tasdeeq karein.",
      // products
      products_title: "Aap ka maal", add_products: "+ Maal add karein", no_products: "Abhi koi maal nahi. Ek minute mein add karein.",
      in_stock_n: "Stock: {n}", out_of_stock: "Stock khatam", hidden: "Chhupa hua", hide: "Chhupayein", show: "Dikhayein",
      edit: "Badlein", name: "Naam", name_ur: "Urdu naam", price: "Qeemat (Rs)", stock: "Stock", description: "Tafseel",
      photo: "Tasveer", add_photo: "Tasveer lagayein", uploading: "Upload ho raha hai…",
      import_title: "Maal add karein", t_type: "Likh kar", t_file: "Sheet / CSV", t_photo: "Price list photo", t_voice: "Voice note",
      type_help: "Har line mein ek cheez: naam, qeemat, stock.", type_example: "Lawn suit 3 piece - Rs 2500 - 10 pcs\nKhussa - 1800 - 4",
      read_list: "List parhein", file_help: "Excel ya Google Sheet ko CSV bana kar chunein (naam, qeemat, stock).", choose_file: "File chunein",
      photo_help: "Apni price list ya rate card ki saaf photo lein.", take_photo: "Photo lein / chunein",
      voice_help: "Bol kar batayein: har cheez ka naam, qeemat aur stock. WhatsApp voice note bhi chun sakte hain.",
      record: "Record karein", stop: "Bas, ruk jayein", choose_voice: "Voice note chunein", recording: "Record ho raha hai…",
      ai_off: "Photo aur voice note ke liye AI abhi band hai. Likh kar ya sheet se add karein.",
      ai_failed: "AI is file ko nahi parh saka. Saaf photo lein ya likh kar add karein.",
      review_title: "Check karein, phir save karein", review_help: "Peela khana andaze se bhara hai. Theek kar lein.",
      save_n: "{n} cheezein save karein", nothing_found: "Is mein koi cheez nahi mili. Misaal ke mutabiq likhein.",
      add_row: "+ Line",
      // links
      links_title: "Apna link share karein", shop_link: "Shop link", chat_link: "AI chat link",
      shop_link_help: "Customer is link par cheezein chun kar khud order karte hain. Instagram bio, Facebook page aur WhatsApp status par lagayein.",
      chat_link_help: "AI assistant Urdu aur Roman Urdu mein sawalon ke jawab deta hai aur order leta hai.",
      copy: "Copy", share_wa: "WhatsApp par share", open: "Khol kar dekhein",
      status_text: "Ab order karna asaan! Yahan cheezein dekhein aur order karein: {url}",
      // more
      more_title: "Mazeed", m_results: "Natije", m_usage: "Qeemat aur istemal", m_settings: "Settings", m_inbox: "AI ke sawal",
      m_help: "Madad", logout: "Logout",
      // settings
      settings_title: "Settings", language: "Zabaan", confirm_method: "Tasdeeq kaise ho?",
      cm_link: "Main WhatsApp se link bhejunga (muft)", cm_call: "Automatic call (abhi test nahi hui)", cm_none: "Main khud faisla karunga",
      courier_setting: "Courier", co_manual: "Main khud courier book karta hoon", co_soon: "Courier se seedha booking (PostEx waghaira) abhi nahi. Jab shuru hogi, yahan bataya jayega.",
      baseline: "Pehle kitne % orders wapas aate thay? (aap ka andaza)", return_cost: "Ek wapsi par kitna nuqsan hota hai? (Rs)",
      baseline_help: "Yeh sirf aap ke natije ke muqable ke liye hai.",
      // usage
      usage_title: "Qeemat aur istemal", plan_line1: "Har mahine pehle {free} bheje gaye orders muft.",
      plan_line2: "Us ke baad Rs {price} fi bheja gaya order.", plan_line3: "Ek mahine mein Rs {cap} se zyada kabhi nahi.",
      plan_line4: "Koi setup fee, card ya contract nahi. Cancel ya return order ka charge nahi lagta jab tak woh bheja na gaya ho.",
      this_month: "Is mahine", shipped_n: "Bheje gaye", free_left: "Muft baqi", bill: "Bill", history_months: "Pichhle mahine",
      no_payment_yet: "Abhi koi payment nahi li ja rahi. Payment ka tareeqa shuru hone se pehle aap ko bataya jayega.",
      // results
      results_title: "Aap ke natije", results_help: "Sirf aap ka asal data. Andaza alag se likha hai.",
      r_orders: "Kul orders", r_shipped: "Bheje", r_delivered: "Pohanch gaye", r_returned: "Wapas / inkaar",
      r_rate: "Wapsi ki sharah", r_rate_before: "Pehle (aap ka andaza)", r_rate_now: "Ab (asal, {n} mukammal deliveries)",
      r_cancel_before: "Customer ne bhejne se pehle cancel kiya", r_saved: "Andazan bachat",
      r_saved_help: "{n} cancel × aap ka diya hua wapsi ka kharcha Rs {cost}", r_saved_missing: "Settings mein wapsi ka kharcha likhein to bachat ka andaza dikhega.",
      r_links: "Tasdeeq links", r_links_line: "{sent} bheje · {opened} khole · {answered} jawab",
      r_first: "Sign up se pehle order tak", r_minutes: "{n} minute", r_none: "Abhi data nahi",
      // inbox
      inbox_title: "AI ke sawal", inbox_help: "Jab AI kisi sawal ka jawab nahi jaanta, chat yahan aati hai.",
      inbox_empty: "Koi sawal baqi nahi.", takeover: "Main jawab dunga", resume: "AI ko wapas dein", reply_ph: "Jawab likhein…", send: "Bhejein",
      // help
      help_title: "Madad", help_1: "Customer shop link se order karte hain, ya aap chat paste kar ke order banate hain.",
      help_2: "Har order ka pata aur khatra check hota hai. Khatre wale orders par WhatsApp se tasdeeq link bhejein.",
      help_3: "Tayyar orders apne courier se book karein aur Ship dabayein. Pohanchne ya wapas aane par batayein.",
      help_4: "Natije page par aap ki asal wapsi ki sharah dikhti hai.",
    },
    ur: {
      app: "CODShield", lang_switch: "Roman", loading: "لوڈ ہو رہا ہے…", retry: "دوبارہ کوشش",
      network: "انٹرنیٹ کا مسئلہ۔ دوبارہ کوشش کریں۔", saved: "محفوظ ہو گیا", copied: "کاپی ہو گیا",
      error: "کچھ غلط ہو گیا۔ دوبارہ کوشش کریں۔", cancel: "رہنے دیں", back: "واپس", save: "محفوظ کریں",
      yes: "ہاں", no: "نہیں", optional: "(ضروری نہیں)", rs: "روپے",
      signup_title: "اپنی دکان ایک منٹ میں بنائیں", signup_sub: "نہ کارڈ نہ فیس۔ ہر مہینے پہلے 30 بھیجے گئے آرڈر مفت۔",
      shop_name: "دکان کا نام", phone: "آپ کا موبائل نمبر", pin: "پن (4 سے 8 ہندسے)",
      pin_hint: "یہ پن لاگ اِن کے لیے ہے۔ کسی کو نہ بتائیں۔", signup_btn: "دکان بنائیں",
      have_account: "پہلے سے اکاؤنٹ ہے؟", login_link: "لاگ اِن کریں", login_title: "لاگ اِن",
      login_btn: "لاگ اِن کریں", no_account: "اکاؤنٹ نہیں ہے؟", signup_link: "نئی دکان بنائیں",
      e_phone_invalid: "پاکستانی موبائل نمبر لکھیں، جیسے 0300 1234567", e_pin_invalid: "پن صرف 4 سے 8 ہندسوں کا ہو",
      e_phone_taken: "اس نمبر پر پہلے سے دکان ہے۔ لاگ اِن کریں۔", e_wrong_login: "نمبر یا پن غلط ہے",
      e_locked: "بہت زیادہ غلط کوششیں۔ 15 منٹ بعد دوبارہ کوشش کریں۔", e_too_many_requests: "بہت زیادہ کوششیں۔ تھوڑی دیر بعد۔",
      nav_orders: "آرڈر", nav_products: "مال", nav_links: "لنک", nav_more: "مزید",
      start_title: "شروع کرنے کے 3 قدم", step_products: "اپنا مال شامل کریں", step_share: "اپنا شاپ لنک شیئر کریں",
      step_first: "پہلا آرڈر لیں", do_it: "کریں",
      orders_title: "آج کے آرڈر", today_n: "آج {n} نئے", new_order: "+ نیا آرڈر",
      v_todo: "باقی کام", v_shipped: "راستے میں", v_done: "مکمل", v_all: "سب",
      ship_all: "تمام تیار آرڈر بھیجیں ({n})", empty_todo: "کوئی کام باقی نہیں۔ شاباش!",
      empty_other: "یہاں ابھی کوئی آرڈر نہیں۔", waiting_n: "{n} آرڈر کسٹمر کی تصدیق کے انتظار میں",
      s_created: "جانچ ہو رہی ہے", s_scoring: "جانچ ہو رہی ہے", s_awaiting_confirmation: "تصدیق کا انتظار",
      s_needs_human: "آپ فیصلہ کریں", s_cleared: "بھیجنے کے لیے تیار", s_confirmed: "کسٹمر نے ہاں کی — تیار",
      s_cancelled: "منسوخ", s_dispatched: "راستے میں", s_delivered: "پہنچ گیا", s_refused: "کسٹمر نے انکار کیا",
      s_returned: "واپس آ گیا",
      r_low: "کم خطرہ", r_medium: "درمیانہ خطرہ", r_high: "زیادہ خطرہ", why: "کیوں؟",
      src_shop_link: "شاپ لنک", src_chat_link: "AI چیٹ", src_paste: "چیٹ پیسٹ", src_manual: "خود لکھا", src_whatsapp: "پرانا ڈیمو",
      a_send_link: "واٹس ایپ پر تصدیق بھیجیں", a_resend: "تصدیق دوبارہ بھیجیں", a_confirmed: "کسٹمر نے ہاں کر دی",
      a_cancel: "آرڈر منسوخ کریں", a_ship: "بھیج دیں", a_delivered: "پہنچ گیا", a_returned: "واپس آ گیا",
      a_refused: "انکار کیا", a_call: "کال", a_whatsapp: "واٹس ایپ", a_details: "تفصیل",
      link_sent: "لنک بھیجا", link_opened: "کسٹمر نے لنک کھولا", link_not_sent: "لنک ابھی نہیں بھیجا",
      ago_min: "{n} منٹ پہلے", ago_hr: "{n} گھنٹے پہلے", ago_day: "{n} دن پہلے",
      confirm_cancel: "یہ آرڈر منسوخ کریں؟ اسٹاک واپس جمع ہو جائے گا۔",
      ship_title: "آرڈر بھیجیں", ship_manual_help: "اپنے کورئیر سے بُک کریں، پھر یہاں بھیج دیں دبائیں۔ کورئیر کا نام اور ٹریکنگ نمبر لکھنا ضروری نہیں۔",
      courier_name: "کورئیر کا نام", tracking_no: "ٹریکنگ نمبر", ship_now: "بھیج دیں",
      ship_cost_free: "اس مہینے {n} مفت آرڈر باقی", ship_cost_paid: "اس آرڈر کے {n} روپے لگیں گے", ship_cost_capped: "اس مہینے کی حد پوری — مزید کوئی چارج نہیں",
      customer: "کسٹمر", address: "پتہ", items: "چیزیں", total: "کل", risk: "خطرہ", history: "تاریخ",
      courier: "کورئیر", tracking: "ٹریکنگ", source: "کہاں سے آیا", cod: "کیش آن ڈیلیوری",
      address_flags: "پتے میں کمی", f_missing_house_number: "گھر نمبر نہیں", f_missing_city: "شہر نہیں",
      f_landmark_only: "صرف نشانی، پورا پتہ نہیں", f_too_short: "پتہ بہت چھوٹا", f_digits_only: "صرف نمبر", f_gibberish: "پتہ سمجھ نہیں آیا",
      new_title: "نیا آرڈر", tab_paste: "چیٹ پیسٹ کریں", tab_manual: "خود لکھیں",
      paste_help: "کسٹمر کی واٹس ایپ یا انسٹاگرام چیٹ یہاں پیسٹ کریں۔ ہم نام، نمبر، پتہ اور چیزیں نکال دیں گے۔ آپ دیکھ کر آرڈر بنائیں۔",
      paste_ph: "چیٹ یہاں پیسٹ کریں…", read_chat: "چیٹ پڑھیں", reading: "پڑھ رہے ہیں…",
      check_these: "یہ دیکھ لیں: {list}", m_customer_name: "نام", m_phone: "نمبر", m_address: "پتہ", m_items: "چیزیں",
      c_name: "کسٹمر کا نام", c_phone: "کسٹمر کا موبائل نمبر", c_address: "پورا پتہ (گھر، گلی، علاقہ، شہر)",
      add_item: "+ اور چیز", pick_product: "چیز چنیں", create_order: "آرڈر بنائیں", created: "آرڈر بن گیا",
      need_products: "پہلے اپنا مال شامل کریں۔", e_out_of_stock: "اسٹاک کم ہے: {list}", e_name_required: "کسٹمر کا نام لکھیں",
      e_address_required: "پورا پتہ لکھیں", e_qty_limit: "ایک چیز کے 20 سے زیادہ نہیں", e_no_items: "کم از کم ایک چیز چنیں",
      e_unknown_product: "یہ چیز اب دکان میں نہیں", e_price_changed: "قیمت بدل گئی۔ نئی قیمت دیکھ کر دوبارہ تصدیق کریں۔",
      products_title: "آپ کا مال", add_products: "+ مال شامل کریں", no_products: "ابھی کوئی مال نہیں۔ ایک منٹ میں شامل کریں۔",
      in_stock_n: "اسٹاک: {n}", out_of_stock: "اسٹاک ختم", hidden: "چھپا ہوا", hide: "چھپائیں", show: "دکھائیں",
      edit: "بدلیں", name: "نام", name_ur: "اردو نام", price: "قیمت (روپے)", stock: "اسٹاک", description: "تفصیل",
      photo: "تصویر", add_photo: "تصویر لگائیں", uploading: "اپ لوڈ ہو رہا ہے…",
      import_title: "مال شامل کریں", t_type: "لکھ کر", t_file: "شیٹ / CSV", t_photo: "ریٹ لسٹ کی تصویر", t_voice: "وائس نوٹ",
      type_help: "ہر لائن میں ایک چیز: نام، قیمت، اسٹاک۔", type_example: "لان سوٹ تھری پیس - 2500 روپے - 10 عدد\nکھسہ - 1800 روپے - 4 عدد",
      read_list: "فہرست پڑھیں", file_help: "ایکسل یا گوگل شیٹ کو CSV بنا کر چنیں (نام، قیمت، اسٹاک)۔", choose_file: "فائل چنیں",
      photo_help: "اپنی ریٹ لسٹ کی صاف تصویر لیں۔", take_photo: "تصویر لیں / چنیں",
      voice_help: "بول کر بتائیں: ہر چیز کا نام، قیمت اور اسٹاک۔ واٹس ایپ وائس نوٹ بھی چن سکتے ہیں۔",
      record: "ریکارڈ کریں", stop: "بس، رک جائیں", choose_voice: "وائس نوٹ چنیں", recording: "ریکارڈ ہو رہا ہے…",
      ai_off: "تصویر اور وائس نوٹ کے لیے AI ابھی بند ہے۔ لکھ کر یا شیٹ سے شامل کریں۔",
      ai_failed: "AI یہ فائل نہیں پڑھ سکا۔ صاف تصویر لیں یا لکھ کر شامل کریں۔",
      review_title: "دیکھ لیں، پھر محفوظ کریں", review_help: "پیلا خانہ اندازے سے بھرا ہے۔ ٹھیک کر لیں۔",
      save_n: "{n} چیزیں محفوظ کریں", nothing_found: "اس میں کوئی چیز نہیں ملی۔ مثال کے مطابق لکھیں۔",
      add_row: "+ لائن",
      links_title: "اپنا لنک شیئر کریں", shop_link: "شاپ لنک", chat_link: "AI چیٹ لنک",
      shop_link_help: "کسٹمر اس لنک پر چیزیں چن کر خود آرڈر کرتے ہیں۔ انسٹاگرام بائیو، فیس بک پیج اور واٹس ایپ اسٹیٹس پر لگائیں۔",
      chat_link_help: "AI اسسٹنٹ اردو اور رومن اردو میں سوالوں کے جواب دیتا ہے اور آرڈر لیتا ہے۔",
      copy: "کاپی", share_wa: "واٹس ایپ پر شیئر", open: "کھول کر دیکھیں",
      status_text: "اب آرڈر کرنا آسان! یہاں چیزیں دیکھیں اور آرڈر کریں: {url}",
      more_title: "مزید", m_results: "نتائج", m_usage: "قیمت اور استعمال", m_settings: "سیٹنگز", m_inbox: "AI کے سوال",
      m_help: "مدد", logout: "لاگ آؤٹ",
      settings_title: "سیٹنگز", language: "زبان", confirm_method: "تصدیق کیسے ہو؟",
      cm_link: "میں واٹس ایپ سے لنک بھیجوں گا (مفت)", cm_call: "خودکار کال (ابھی ٹیسٹ نہیں ہوئی)", cm_none: "میں خود فیصلہ کروں گا",
      courier_setting: "کورئیر", co_manual: "میں خود کورئیر بُک کرتا ہوں", co_soon: "کورئیر سے سیدھی بکنگ (پوسٹ ایکس وغیرہ) ابھی نہیں۔ جب شروع ہوگی، یہاں بتایا جائے گا۔",
      baseline: "پہلے کتنے فیصد آرڈر واپس آتے تھے؟ (آپ کا اندازہ)", return_cost: "ایک واپسی پر کتنا نقصان ہوتا ہے؟ (روپے)",
      baseline_help: "یہ صرف آپ کے نتائج کے مقابلے کے لیے ہے۔",
      usage_title: "قیمت اور استعمال", plan_line1: "ہر مہینے پہلے {free} بھیجے گئے آرڈر مفت۔",
      plan_line2: "اس کے بعد {price} روپے فی بھیجا گیا آرڈر۔", plan_line3: "ایک مہینے میں {cap} روپے سے زیادہ کبھی نہیں۔",
      plan_line4: "نہ سیٹ اپ فیس، نہ کارڈ، نہ کنٹریکٹ۔ منسوخ یا نہ بھیجے گئے آرڈر کا کوئی چارج نہیں۔",
      this_month: "اس مہینے", shipped_n: "بھیجے گئے", free_left: "مفت باقی", bill: "بل", history_months: "پچھلے مہینے",
      no_payment_yet: "ابھی کوئی ادائیگی نہیں لی جا رہی۔ ادائیگی کا طریقہ شروع ہونے سے پہلے آپ کو بتایا جائے گا۔",
      results_title: "آپ کے نتائج", results_help: "صرف آپ کا اصل ڈیٹا۔ اندازہ الگ سے لکھا ہے۔",
      r_orders: "کل آرڈر", r_shipped: "بھیجے", r_delivered: "پہنچ گئے", r_returned: "واپس / انکار",
      r_rate: "واپسی کی شرح", r_rate_before: "پہلے (آپ کا اندازہ)", r_rate_now: "اب (اصل، {n} مکمل ڈیلیوریاں)",
      r_cancel_before: "کسٹمر نے بھیجنے سے پہلے منسوخ کیا", r_saved: "اندازاً بچت",
      r_saved_help: "{n} منسوخ × آپ کا بتایا ہوا واپسی کا خرچ {cost} روپے", r_saved_missing: "سیٹنگز میں واپسی کا خرچ لکھیں تو بچت کا اندازہ دکھے گا۔",
      r_links: "تصدیقی لنک", r_links_line: "{sent} بھیجے · {opened} کھولے · {answered} جواب",
      r_first: "سائن اپ سے پہلے آرڈر تک", r_minutes: "{n} منٹ", r_none: "ابھی ڈیٹا نہیں",
      inbox_title: "AI کے سوال", inbox_help: "جب AI کسی سوال کا جواب نہیں جانتا، چیٹ یہاں آتی ہے۔",
      inbox_empty: "کوئی سوال باقی نہیں۔", takeover: "میں جواب دوں گا", resume: "AI کو واپس دیں", reply_ph: "جواب لکھیں…", send: "بھیجیں",
      help_title: "مدد", help_1: "کسٹمر شاپ لنک سے آرڈر کرتے ہیں، یا آپ چیٹ پیسٹ کر کے آرڈر بناتے ہیں۔",
      help_2: "ہر آرڈر کا پتہ اور خطرہ جانچا جاتا ہے۔ خطرے والے آرڈر پر واٹس ایپ سے تصدیقی لنک بھیجیں۔",
      help_3: "تیار آرڈر اپنے کورئیر سے بُک کریں اور بھیج دیں دبائیں۔ پہنچنے یا واپس آنے پر بتائیں۔",
      help_4: "نتائج کے صفحے پر آپ کی اصل واپسی کی شرح دکھتی ہے۔",
    },
  };

  // Risk reasons arrive in English from risk.py; show them in the seller's language.
  const REASONS = {
    "Order value adds return risk.": { roman: "Order ki raqam zyada hai.", ur: "آرڈر کی رقم زیادہ ہے۔" },
    "No previous orders from this customer.": { roman: "Is customer ka pehla order hai.", ur: "اس کسٹمر کا پہلا آرڈر ہے۔" },
    "Order was placed outside usual daytime hours.": { roman: "Order raat der se aaya.", ur: "آرڈر رات دیر سے آیا۔" },
    "Several recent orders from this customer.": { roman: "Is customer ke 24 ghante mein kai orders.", ur: "اس کسٹمر کے 24 گھنٹے میں کئی آرڈر۔" },
    "This phone had 2 or more refused or returned orders with this shop.": { roman: "Is number ke 2 ya zyada orders pehle wapas aaye.", ur: "اس نمبر کے 2 یا زیادہ آرڈر پہلے واپس آئے۔" },
    "Past orders were refused or returned.": { roman: "Pehle orders wapas aaye thay.", ur: "پہلے آرڈر واپس آئے تھے۔" },
    "Address flag: missing_house_number.": { roman: "Pate mein ghar number nahi.", ur: "پتے میں گھر نمبر نہیں۔" },
    "Address flag: missing_city.": { roman: "Pate mein shehar nahi.", ur: "پتے میں شہر نہیں۔" },
    "Address flag: landmark_only.": { roman: "Sirf nishani di, poora pata nahi.", ur: "صرف نشانی دی، پورا پتہ نہیں۔" },
    "Address flag: too_short.": { roman: "Pata bohat chhota hai.", ur: "پتہ بہت چھوٹا ہے۔" },
    "Address flag: digits_only.": { roman: "Pate mein sirf number hain.", ur: "پتے میں صرف نمبر ہیں۔" },
    "Address flag: gibberish.": { roman: "Pata samajh nahi aaya.", ur: "پتہ سمجھ نہیں آیا۔" },
    "No strong return-risk signals found.": { roman: "Koi khaas khatra nahi mila.", ur: "کوئی خاص خطرہ نہیں ملا۔" },
  };

  const params = new URLSearchParams(location.search);
  let lang = params.get("lang") || localStorage.getItem("cs_lang") || "";

  function t(key, vars) {
    const table = S[lang] || S.roman;
    let s = table[key] ?? S.roman[key] ?? key;
    if (vars) for (const k in vars) s = s.split("{" + k + "}").join(vars[k]);
    return s;
  }
  function reason(text) {
    const hit = REASONS[text];
    if (hit) return hit[lang] || hit.roman;
    const q = /^Address quality (?:is very low|is low|needs review)/.exec(text || "");
    if (q) return lang === "ur" ? "پتہ واضح نہیں۔" : "Pata wazeh nahi.";
    const h = /^Customer history: (\d+) delivered, (\d+) refused\/returned/.exec(text || "");
    if (h) return lang === "ur" ? `پہلے ${h[1]} پہنچے، ${h[2]} واپس آئے۔` : `Pehle ${h[1]} pohanche, ${h[2]} wapas aaye.`;
    return text;
  }
  function apply(next) {
    lang = next === "ur" ? "ur" : "roman";
    localStorage.setItem("cs_lang", lang);
    document.documentElement.lang = lang === "ur" ? "ur" : "en";
    document.documentElement.dir = lang === "ur" ? "rtl" : "ltr";
    document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
    document.querySelectorAll("[data-tp]").forEach((el) => { el.placeholder = t(el.dataset.tp); });
  }
  // Pages add their own strings: I18N.extend({roman: {...}, ur: {...}}).
  function extend(more) { for (const l in more) Object.assign(S[l], more[l]); }
  window.I18N = {
    t, reason, apply, extend,
    get lang() { return lang; },
    init(defaultLang) { apply(lang || defaultLang || "roman"); },
    toggle() { apply(lang === "ur" ? "roman" : "ur"); },
    has: (l) => !!localStorage.getItem("cs_lang") || !!params.get("lang"),
  };
})();
